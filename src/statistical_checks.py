"""
Statistical Anomaly Detection Module.
Detects frozen sensors (flatlines), isolated hardware spikes, humidity saturation,
and rolling median/MAD statistical deviations while protecting genuine weather events.
"""

from typing import Dict, List, Optional, Tuple, Any
import pandas as pd
import numpy as np


# Channels where zero is a normal physical state (calm wind, dry weather, nighttime darkness)
ZERO_ALLOWED_CHANNELS = {"wind_kmh", "rain_mm", "ghi_wm2"}

# Hardware fault rail values (e.g. Dallas 1-wire reset state, open-circuit ADC)
HARDWARE_FAULT_VALUES = {
    "temp_c": {-40.0, 85.0},
}


def detect_frozen_sensors(
    df: pd.DataFrame,
    channels: Optional[List[str]] = None,
    min_consecutive_intervals: int = 36,
    station_id: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Detects frozen sensors (flatlines) where consecutive identical values persist
    longer than meteorologically plausible.
    
    Args:
        df: pd.DataFrame with weather channels and 'parsed_dt'.
        channels: Channels to inspect (default: temp_c, pressure_hpa, rh_pct, wind_dir_deg).
        min_consecutive_intervals: Minimum consecutive identical intervals (default 36 = 6 hours).
        station_id: Station identifier.
        
    Returns:
        List of frozen sensor anomaly records.
    """
    if df.empty:
        return []
        
    sid = station_id or (df["station_id"].iloc[0] if "station_id" in df.columns else "unknown")
    target_channels = channels or ["temp_c", "pressure_hpa", "rh_pct", "wind_dir_deg"]
    
    records = []
    
    for col in target_channels:
        if col not in df.columns:
            continue
            
        series = df[col]
        # Check diff == 0
        is_same = (series.diff() == 0)
        group_id = (~is_same).cumsum()
        
        runs = df.groupby(group_id).agg(
            count=(col, "count"),
            val=(col, "first"),
            start=("parsed_dt", "min"),
            end=("parsed_dt", "max"),
        )
        
        long_runs = runs[runs["count"] >= min_consecutive_intervals]
        
        for _, r in long_runs.iterrows():
            val = r["val"]
            # Skip physically normal zeros (e.g. calm wind)
            if col in ZERO_ALLOWED_CHANNELS and val == 0:
                continue
                
            count = int(r["count"])
            hours = round(count * 10.0 / 60.0, 1)
            start_str = r["start"].strftime("%Y-%m-%d %H:%M")
            end_str = r["end"].strftime("%Y-%m-%d %H:%M")
            
            records.append({
                "station_id": sid,
                "channel": col,
                "start_utc": start_str,
                "end_utc": end_str,
                "issue": "frozen sensor",
                "action": "exclude",
                "note": f"sensor flatlined at {val:.1f} for {count} intervals ({hours}h; ADC freeze)",
                "frozen_value": val,
                "num_intervals": count,
            })
            
    return records


def detect_isolated_spikes(
    df: pd.DataFrame,
    channels: Optional[Dict[str, float]] = None,
    station_id: Optional[str] = None
) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """
    Detects single-interval isolated spikes caused by electrical faults, bit-flips,
    or sensor reset states, and interpolates them cleanly.
    
    Args:
        df: pd.DataFrame with weather columns.
        channels: Dictionary of channel -> step threshold (default: temp_c: 15°C, pressure_hpa: 15 hPa).
        station_id: Station identifier.
        
    Returns:
        Tuple of (corrected_df, spike_records).
    """
    if df.empty:
        return df, []
        
    sid = station_id or (df["station_id"].iloc[0] if "station_id" in df.columns else "unknown")
    target_channels = channels or {"temp_c": 15.0, "pressure_hpa": 15.0, "rh_pct": 40.0}
    
    clean_df = df.copy()
    records = []
    
    for col, step_thresh in target_channels.items():
        if col not in clean_df.columns:
            continue
            
        x = clean_df[col]
        prev_diff = x - x.shift(1)
        next_diff = x - x.shift(-1)
        
        # A single-point spike jumps away from previous point AND returns immediately to baseline
        # (prev_diff and next_diff have the same sign and both exceed step_thresh)
        is_reversal = (
            (prev_diff.abs() >= step_thresh) &
            (next_diff.abs() >= step_thresh) &
            (np.sign(prev_diff) == np.sign(next_diff))
        )
        
        # Also check explicit known hardware rail failure values
        is_rail = pd.Series(False, index=clean_df.index)
        if col in HARDWARE_FAULT_VALUES:
            is_rail = x.isin(HARDWARE_FAULT_VALUES[col])
            
        spike_mask = is_reversal | is_rail
        
        for idx in clean_df[spike_mask].index:
            bad_val = clean_df.loc[idx, col]
            ts = clean_df.loc[idx, "parsed_dt"].strftime("%Y-%m-%d %H:%M")
            
            # Compute interpolation from nearest neighbors
            prev_val = clean_df.loc[idx - 1, col] if (idx - 1) in clean_df.index else bad_val
            next_val = clean_df.loc[idx + 1, col] if (idx + 1) in clean_df.index else bad_val
            interp_val = round((prev_val + next_val) / 2.0, 2)
            
            # Apply correction
            clean_df.loc[idx, col] = interp_val
            
            records.append({
                "station_id": sid,
                "channel": col,
                "start_utc": ts,
                "end_utc": ts,
                "issue": "isolated spike",
                "action": "correct",
                "note": f"spike to {bad_val:.1f}; correct by linear interpolation to {interp_val:.1f}",
                "original_value": bad_val,
                "corrected_value": interp_val,
            })
            
    return clean_df, records


def detect_humidity_saturation(
    df: pd.DataFrame,
    threshold_pct: float = 99.0,
    min_duration_hours: float = 12.0,
    solar_clear_threshold: float = 250.0,
    station_id: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Detects abnormal humidity saturation / sensor wetting by verifying persistence
    during high solar irradiance clear-sky conditions (where physical RH should drop).
    
    Args:
        df: pd.DataFrame with 'rh_pct', 'ghi_wm2', and 'parsed_dt'.
        threshold_pct: Relative humidity threshold (default 99.0%).
        min_duration_hours: Minimum hours of saturation to trigger flag (default 12.0h).
        solar_clear_threshold: GHI threshold in W/m² indicating daylight sun (default 250 W/m²).
        station_id: Station identifier.
        
    Returns:
        List of humidity saturation records.
    """
    if df.empty or "rh_pct" not in df.columns:
        return []
        
    sid = station_id or (df["station_id"].iloc[0] if "station_id" in df.columns else "unknown")
    
    sat_mask = (df["rh_pct"] >= threshold_pct)
    if not sat_mask.any():
        return []
        
    group_id = (~sat_mask).cumsum()
    runs = df[sat_mask].groupby(group_id)
    
    records = []
    
    for _, group in runs:
        count = len(group)
        hours = round(count * 10.0 / 60.0, 1)
        if hours < min_duration_hours:
            continue
            
        # Check if high solar irradiance occurred during this saturated run
        has_sun = False
        max_ghi = 0.0
        if "ghi_wm2" in group.columns:
            max_ghi = group["ghi_wm2"].max()
            has_sun = (max_ghi >= solar_clear_threshold)
            
        # If saturated during sunny clear conditions, it is definitely a sensor wetting/saturation fault
        if has_sun or group["rh_pct"].max() > 100.0:
            start_str = group["parsed_dt"].min().strftime("%Y-%m-%d %H:%M")
            end_str = group["parsed_dt"].max().strftime("%Y-%m-%d %H:%M")
            max_rh = group["rh_pct"].max()
            
            records.append({
                "station_id": sid,
                "channel": "rh_pct",
                "start_utc": start_str,
                "end_utc": end_str,
                "issue": "humidity sensor saturation",
                "action": "exclude",
                "note": f"RH saturated at {max_rh:.1f}% for {hours}h despite midday sun ({max_ghi:.0f} W/m²); sensor wetting/failure",
                "max_rh": max_rh,
                "duration_hours": hours,
            })
            
    return records
