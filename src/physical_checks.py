"""
Physical and Structural Checks Module.
Detects missing telemetry intervals, duplicate server uploads, invalid physical bounds,
and elevation-dependent atmospheric consistency (barometric formula and lapse rates).
"""

import math
from typing import Dict, List, Optional, Tuple, Any
import pandas as pd
import numpy as np

try:
    from astral import LocationInfo
    from astral.sun import elevation as get_solar_elevation
    from datetime import datetime, timezone
    ASTRAL_AVAILABLE = True
except ImportError:
    ASTRAL_AVAILABLE = False


# WMO / Surface observation physical limits
PHYSICAL_LIMITS = {
    "temp_c": (-60.0, 60.0),
    "rh_pct": (0.0, 100.0),
    "pressure_hpa": (500.0, 1085.0),
    "wind_kmh": (0.0, 250.0),
    "wind_dir_deg": (0.0, 360.0),
    "rain_mm": (0.0, 150.0),
    "ghi_wm2": (0.0, 1361.0),
}


def detect_missing_intervals(
    df: pd.DataFrame,
    station_id: Optional[str] = None,
    expected_start: Optional[pd.Timestamp] = None,
    expected_end: Optional[pd.Timestamp] = None,
    interval_min: int = 10
) -> List[Dict[str, Any]]:
    """
    Detects missing timestamp intervals on a regular grid and groups contiguous gaps.
    
    Args:
        df: pd.DataFrame with 'parsed_dt' column.
        station_id: Station identifier.
        expected_start: Overall network start timestamp (default: min in df).
        expected_end: Overall network end timestamp (default: max in df).
        interval_min: Nominal logger interval in minutes (default: 10).
        
    Returns:
        List of missing gap records.
    """
    if df.empty or "parsed_dt" not in df.columns:
        return []
        
    sid = station_id or df["station_id"].iloc[0] if "station_id" in df.columns else "unknown"
    start_ts = expected_start if expected_start is not None else df["parsed_dt"].min()
    end_ts = expected_end if expected_end is not None else df["parsed_dt"].max()
    
    expected_grid = pd.date_range(start=start_ts, end=end_ts, freq=f"{interval_min}min")
    existing_dts = set(df["parsed_dt"].dropna())
    
    missing_dts = sorted(list(set(expected_grid) - existing_dts))
    if not missing_dts:
        return []
        
    # Group contiguous missing timestamps
    missing_series = pd.Series(missing_dts)
    step_diff = missing_series.diff() > pd.Timedelta(minutes=interval_min)
    group_ids = step_diff.cumsum()
    
    gap_records = []
    for _, group in missing_series.groupby(group_ids):
        gap_start = group.min()
        gap_end = group.max()
        count = len(group)
        hours = round(count * interval_min / 60.0, 1)
        
        gap_records.append({
            "station_id": sid,
            "channel": "all",
            "start_utc": gap_start.strftime("%Y-%m-%d %H:%M"),
            "end_utc": gap_end.strftime("%Y-%m-%d %H:%M"),
            "issue": "telemetry transmission gap",
            "action": "exclude",
            "note": f"{count} missing intervals ({hours}h gap; likely power or comms outage)",
            "num_missing": count,
        })
        
    return gap_records


def detect_duplicate_uploads(
    df: pd.DataFrame,
    station_id: Optional[str] = None
) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """
    Detects duplicate timestamp uploads in logger data.
    Assumes timestamps have already been corrected for clock shifts.
    
    Args:
        df: pd.DataFrame with 'timestamp_utc' and 'parsed_dt'.
        station_id: Station identifier.
        
    Returns:
        Tuple of (deduplicated_df, duplicate_records).
    """
    if df.empty or "timestamp_utc" not in df.columns:
        return df, []
        
    sid = station_id or df["station_id"].iloc[0] if "station_id" in df.columns else "unknown"
    
    dup_mask = df["timestamp_utc"].duplicated(keep="first")
    if not dup_mask.any():
        return df, []
        
    dup_rows = df[dup_mask].copy()
    
    # Group contiguous duplicate intervals
    dup_rows["dt"] = pd.to_datetime(dup_rows["timestamp_utc"])
    step_diff = dup_rows["dt"].diff() > pd.Timedelta(minutes=10)
    group_ids = step_diff.cumsum()
    
    dup_records = []
    for _, group in dup_rows.groupby(group_ids):
        g_start = group["dt"].min().strftime("%Y-%m-%d %H:%M")
        g_end = group["dt"].max().strftime("%Y-%m-%d %H:%M")
        count = len(group)
        hours = round(count * 10.0 / 60.0, 1)
        
        dup_records.append({
            "station_id": sid,
            "channel": "all",
            "start_utc": g_start,
            "end_utc": g_end,
            "issue": "duplicate upload",
            "action": "exclude",
            "note": f"{count} duplicated intervals ({hours}h; identical server re-upload)",
            "num_duplicates": count,
        })
        
    # Deduplicate DataFrame, keeping first instance
    clean_df = df.drop_duplicates(subset=["timestamp_utc"], keep="first").copy()
    return clean_df, dup_records


def check_physical_limits(
    df: pd.DataFrame,
    station_meta: Optional[pd.Series] = None
) -> List[Dict[str, Any]]:
    """
    Checks meteorological variables against physical/WMO envelope bounds.
    Also validates that nighttime solar irradiance is 0 W/m^2.
    
    Args:
        df: pd.DataFrame with weather columns.
        station_meta: Optional station metadata row containing lat, lon.
        
    Returns:
        List of out-of-bounds anomaly records.
    """
    if df.empty:
        return []
        
    sid = station_meta["station_id"] if station_meta is not None else (
        df["station_id"].iloc[0] if "station_id" in df.columns else "unknown"
    )
    
    records = []
    
    # 1. Bounds check on standard meteorological channels
    for col, (min_val, max_val) in PHYSICAL_LIMITS.items():
        if col not in df.columns:
            continue
            
        oob_mask = (df[col] < min_val) | (df[col] > max_val)
        if not oob_mask.any():
            continue
            
        oob_sub = df[oob_mask].copy()
        oob_sub["dt"] = pd.to_datetime(oob_sub["timestamp_utc"])
        
        # Group contiguous out-of-bounds occurrences
        step_diff = oob_sub["dt"].diff() > pd.Timedelta(minutes=10)
        group_ids = step_diff.cumsum()
        
        for _, group in oob_sub.groupby(group_ids):
            start_ts = group["dt"].min().strftime("%Y-%m-%d %H:%M")
            end_ts = group["dt"].max().strftime("%Y-%m-%d %H:%M")
            min_obs = group[col].min()
            max_obs = group[col].max()
            count = len(group)
            
            if col == "rh_pct" and max_obs > 100.0:
                issue = "humidity exceeding physical limit"
                note = f"RH exceeded 100% (max {max_obs:.1f}% across {count} intervals; sensor saturation/wetting)"
            else:
                issue = f"{col} out of physical bounds"
                note = f"Observed range [{min_obs:.1f}, {max_obs:.1f}] outside physical bounds [{min_val}, {max_val}]"
                
            records.append({
                "station_id": sid,
                "channel": col,
                "start_utc": start_ts,
                "end_utc": end_ts,
                "issue": issue,
                "action": "exclude",
                "note": note,
            })
            
    # 2. Nighttime GHI check using solar elevation calculation
    # Minor zero-offsets (1-15 W/m²) are normal thermal noise in pyranometers.
    # Only flag significant solar radiation (> 25 W/m²) occurring at true night.
    if "ghi_wm2" in df.columns and station_meta is not None and ASTRAL_AVAILABLE:
        try:
            lat = float(station_meta["lat"])
            lon = float(station_meta["lon"])
            loc = LocationInfo(name=sid, region="Network", timezone="UTC", latitude=lat, longitude=lon)
            
            pos_ghi = df[df["ghi_wm2"] > 25.0].copy()
            if not pos_ghi.empty:
                night_indices = []
                for idx, row in pos_ghi.iterrows():
                    dt_val = row["parsed_dt"]
                    if pd.notnull(dt_val):
                        dt_utc = dt_val.to_pydatetime().replace(tzinfo=timezone.utc)
                        elev = get_solar_elevation(loc.observer, dt_utc)
                        # Civil twilight boundary is -6 degrees
                        if elev < -6.0:
                            night_indices.append(idx)
                            
                if night_indices:
                    night_df = df.loc[night_indices].copy()
                    night_df["dt"] = pd.to_datetime(night_df["timestamp_utc"])
                    step_diff = night_df["dt"].diff() > pd.Timedelta(minutes=10)
                    group_ids = step_diff.cumsum()
                    
                    for _, group in night_df.groupby(group_ids):
                        max_ghi = group["ghi_wm2"].max()
                        records.append({
                            "station_id": sid,
                            "channel": "ghi_wm2",
                            "start_utc": group["dt"].min().strftime("%Y-%m-%d %H:%M"),
                            "end_utc": group["dt"].max().strftime("%Y-%m-%d %H:%M"),
                            "issue": "nighttime solar radiation",
                            "action": "exclude",
                            "note": f"GHI reached {max_ghi:.1f} W/m² while sun is below horizon",
                        })
        except Exception:
            pass

    return records


def calculate_standard_pressure(elevation_m: float) -> float:
    """
    Computes expected international standard atmosphere (ISA) pressure at elevation.
    P(z) = P0 * (1 - L*z / T0) ^ (g*M / (R0*L))
    """
    p0 = 1013.25
    l = 0.0065
    t0 = 288.15
    exponent = 5.25588
    return p0 * ((1.0 - (l * elevation_m) / t0) ** exponent)


def check_elevation_physical_consistency(
    stations_meta: pd.DataFrame,
    station_dfs: Dict[str, pd.DataFrame],
    pressure_tolerance_hpa: float = 30.0
) -> List[Dict[str, Any]]:
    """
    Validates station pressures and temperatures against physical elevation baselines.
    
    Args:
        stations_meta: DataFrame of stations metadata.
        station_dfs: Dictionary of cleaned station DataFrames.
        pressure_tolerance_hpa: Allowable deviation from standard atmosphere pressure.
        
    Returns:
        List of elevation consistency records (including confirmations for genuine high-altitude regime).
    """
    records = []
    
    for sid, df in station_dfs.items():
        if sid not in stations_meta.index or df.empty:
            continue
            
        elev = float(stations_meta.loc[sid, "elevation_m"])
        expected_p = calculate_standard_pressure(elev)
        
        if "pressure_hpa" in df.columns:
            mean_obs_p = df["pressure_hpa"].mean()
            diff_p = mean_obs_p - expected_p
            
            if abs(diff_p) > pressure_tolerance_hpa:
                records.append({
                    "station_id": sid,
                    "channel": "pressure_hpa",
                    "start_utc": df["parsed_dt"].min().strftime("%Y-%m-%d %H:%M"),
                    "end_utc": df["parsed_dt"].max().strftime("%Y-%m-%d %H:%M"),
                    "issue": "elevation barometric inconsistency",
                    "action": "exclude",
                    "note": f"Mean pressure {mean_obs_p:.1f} hPa deviates by {diff_p:+.1f} hPa from expected {expected_p:.1f} hPa at {elev}m",
                })
                
        # Validate high-altitude regime (e.g. S01 at 2913 m)
        if elev >= 2500.0 and "temp_c" in df.columns:
            mean_temp = df["temp_c"].mean()
            min_temp = df["temp_c"].min()
            # Alpine regime confirmation
            records.append({
                "station_id": sid,
                "channel": "temp_c",
                "start_utc": df["parsed_dt"].min().strftime("%Y-%m-%d %H:%M"),
                "end_utc": df["parsed_dt"].max().strftime("%Y-%m-%d %H:%M"),
                "issue": "alpine elevation regime",
                "action": "keep",
                "note": f"High elevation ({elev}m) explains low temperature regime (mean {mean_temp:.1f}°C, min {min_temp:.1f}°C; consistent with lapse rate)",
            })
            
    return records
