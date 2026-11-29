"""
Advanced Contextual Checks Module.
Implements spatial cross-station comparisons, elevation-aware peer baselines,
pressure calibration shift detection, wind anemometer scaling discrepancy detection,
and rainfall blockage / maintenance flush artifact detection.
"""

from typing import Dict, List, Optional, Tuple, Any
import pandas as pd
import numpy as np


def detect_pressure_calibration_shifts(
    stations_df: pd.DataFrame,
    clean_data: Dict[str, pd.DataFrame],
    max_elevation_gap_m: float = 500.0,
    step_threshold_hpa: float = 4.0
) -> List[Dict[str, Any]]:
    """
    Detects persistent step changes in station pressure calibration by comparing
    against nearest elevation-matched peer stations.
    
    Args:
        stations_df: pd.DataFrame of stations metadata indexed by station_id.
        clean_data: Dict mapping station_id -> cleaned DataFrame.
        max_elevation_gap_m: Maximum elevation difference to consider peer stations (default 500m).
        step_threshold_hpa: Minimum persistent step change in hPa (default 4.0 hPa).
        
    Returns:
        List of pressure calibration shift records.
    """
    elevs = stations_df["elevation_m"]
    
    # Build aligned pressure DataFrame
    p_dict = {}
    for sid, df in clean_data.items():
        if "pressure_hpa" in df.columns and "parsed_dt" in df.columns:
            p_dict[sid] = df.set_index("parsed_dt")["pressure_hpa"]
            
    if not p_dict:
        return []
        
    p_df = pd.DataFrame(p_dict)
    records = []
    
    for sid in p_df.columns:
        if sid not in elevs.index:
            continue
            
        my_elev = elevs[sid]
        other_elevs = elevs.drop(sid)
        
        # Select peers within max_elevation_gap_m
        elev_diffs = other_elevs.sub(my_elev).abs()
        close_peers = elev_diffs[elev_diffs <= max_elevation_gap_m].nsmallest(3).index.tolist()
        
        # If no peers within elevation gap, skip (e.g. isolated high peak S01)
        if len(close_peers) < 2:
            continue
            
        # Correct peer pressures to target station elevation using barometric gradient dp/dz ~ -0.11 hPa/m
        peer_pressures = []
        for p_sid in close_peers:
            if p_sid in p_df.columns:
                dz = my_elev - elevs[p_sid]
                p_corr = p_df[p_sid] - 0.11 * dz
                peer_pressures.append(p_corr)
                
        if not peer_pressures:
            continue
            
        peers_median = pd.concat(peer_pressures, axis=1).median(axis=1)
        diff = p_df[sid] - peers_median
        
        # 1-day resampled difference
        daily_diff = diff.resample("D").median()
        
        # Evaluate 5-day pre-window vs 5-day post-window rolling step
        pre_med = daily_diff.rolling(5, min_periods=2).median().shift(1)
        post_med = daily_diff.iloc[::-1].rolling(5, min_periods=2).median().shift(1).iloc[::-1]
        step = post_med - pre_med
        
        step_hits = step[step.abs() >= step_threshold_hpa]
        if not step_hits.empty:
            best_dt = step_hits.abs().idxmax()
            shift_val = round(float(step_hits.loc[best_dt]), 2)
            
            # Find the exact transition timestamp within +-24 hours of best_dt
            search_start = best_dt - pd.Timedelta(days=1)
            search_end = best_dt + pd.Timedelta(days=1)
            local_diff = diff.loc[search_start:search_end]
            
            # Step detection on local 10-minute diff: moving average jump
            roll_diff = local_diff.rolling(36).mean()
            step_gradient = roll_diff.diff(36)
            if not step_gradient.dropna().empty:
                transition_ts = step_gradient.abs().idxmax()
                # Onset is approximately 6 hours before transition peak
                start_ts = transition_ts - pd.Timedelta(hours=6)
            else:
                start_ts = best_dt
                
            end_ts = p_df[sid].dropna().index.max()
            
            records.append({
                "station_id": sid,
                "channel": "pressure_hpa",
                "start_utc": start_ts.strftime("%Y-%m-%d %H:%M"),
                "end_utc": end_ts.strftime("%Y-%m-%d %H:%M"),
                "issue": "pressure calibration shift",
                "action": "correct",
                "note": f"sensor board replacement offset {shift_val:+.2f} hPa relative to peers; correct by subtracting {shift_val:+.2f} hPa",
                "offset_hpa": shift_val,
            })
            
    return records


def detect_wind_scaling_discrepancies(
    stations_df: pd.DataFrame,
    clean_data: Dict[str, pd.DataFrame],
    min_ratio_change_factor: float = 2.5,
    min_active_wind_kmh: float = 3.0
) -> List[Dict[str, Any]]:
    """
    Detects persistent scaling discrepancies in anemometers caused by uncalibrated
    hardware replacement (e.g. pulse rate multiplier mismatch).
    
    Args:
        stations_df: pd.DataFrame of stations metadata.
        clean_data: Dict of cleaned station DataFrames.
        min_ratio_change_factor: Minimum factor change in peer ratio (default 2.5x).
        min_active_wind_kmh: Minimum wind speed to consider in ratio calculation.
        
    Returns:
        List of wind scaling discrepancy records.
    """
    w_dict = {}
    for sid, df in clean_data.items():
        if "wind_kmh" in df.columns and "parsed_dt" in df.columns:
            w_dict[sid] = df.set_index("parsed_dt")["wind_kmh"]
            
    if not w_dict:
        return []
        
    w_df = pd.DataFrame(w_dict)
    records = []
    
    for sid in w_df.columns:
        other_stations = w_df.drop(columns=[sid])
        # Filter for active regional wind periods
        peers_active = other_stations.median(axis=1)
        valid_mask = (peers_active >= min_active_wind_kmh) & (w_df[sid] > 0)
        
        ratio = (w_df.loc[valid_mask, sid] / peers_active.loc[valid_mask])
        daily_ratio = ratio.resample("D").median().dropna()
        
        if len(daily_ratio) < 10:
            continue
            
        pre_ratio = daily_ratio.rolling(5, min_periods=2).median().shift(1)
        post_ratio = daily_ratio.iloc[::-1].rolling(5, min_periods=2).median().shift(1).iloc[::-1]
        factor_change = pre_ratio / (post_ratio + 1e-4)
        
        big_drops = factor_change[factor_change >= min_ratio_change_factor]
        if not big_drops.empty:
            transition_dt = big_drops.idxmax()
            
            # Compute robust overall medians before and after the detected transition
            ratio_before = float(ratio.loc[:transition_dt].median())
            ratio_after = float(ratio.loc[transition_dt:].median())
            scale_drop = round(ratio_before / (ratio_after + 1e-4), 2)
            
            end_ts = w_df[sid].dropna().index.max()
            start_ts = transition_dt.strftime("%Y-%m-%d 00:00")
            
            records.append({
                "station_id": sid,
                "channel": "wind_kmh",
                "start_utc": start_ts,
                "end_utc": end_ts.strftime("%Y-%m-%d %H:%M"),
                "issue": "anemometer scaling discrepancy",
                "action": "correct",
                "note": f"replacement anemometer scaling mismatch ({scale_drop:.1f}x drop vs peers); correct by multiplying by {scale_drop:.1f}x",
                "scale_factor": scale_drop,
            })
            
    return records


def detect_rainfall_inconsistencies(
    clean_data: Dict[str, pd.DataFrame],
    min_regional_storm_mm: float = 15.0,
    max_blocked_mm: float = 1.0,
    min_flush_rate_mm: float = 15.0
) -> List[Dict[str, Any]]:
    """
    Detects both rain gauge funnel blockages (clogged funnel recording zero rain
    during regional storms) and maintenance cleaning flush artifacts (sudden dump of
    accumulated water when cleaned).
    
    Args:
        clean_data: Dict of cleaned station DataFrames.
        min_regional_storm_mm: Minimum regional storm rain (mm) to evaluate blockage (default 15mm).
        max_blocked_mm: Maximum rain recorded by blocked gauge during storm (default 1.0mm).
        min_flush_rate_mm: Minimum burst rain in <= 30 min to flag as flush (default 15mm).
        
    Returns:
        List of rainfall anomaly records.
    """
    r_dict = {}
    for sid, df in clean_data.items():
        if "rain_mm" in df.columns and "parsed_dt" in df.columns:
            r_dict[sid] = df.set_index("parsed_dt")["rain_mm"]
            
    if not r_dict:
        return []
        
    r_df = pd.DataFrame(r_dict).fillna(0.0)
    records = []
    
    # 1. Gauge blockage detection during regional rainstorms
    # Calculate daily rainfall across network
    daily_rain = r_df.resample("D").sum()
    
    for sid in r_df.columns:
        peers_rain = daily_rain.drop(columns=[sid]).median(axis=1)
        # Identify multi-day storm windows where peers had significant rain
        storm_days = peers_rain[peers_rain >= 8.0].index
        
        if not storm_days.empty:
            # Group contiguous storm days
            day_diff = storm_days.to_series().diff() > pd.Timedelta(days=1)
            storm_groups = day_diff.cumsum()
            
            for _, group in storm_days.to_series().groupby(storm_groups):
                g_start = group.min()
                g_end = group.max() + pd.Timedelta(hours=23, minutes=50)
                
                peer_storm_tot = float(peers_rain.loc[group].sum())
                station_storm_tot = float(daily_rain.loc[group, sid].sum())
                
                if peer_storm_tot >= min_regional_storm_mm and station_storm_tot <= max_blocked_mm:
                    records.append({
                        "station_id": sid,
                        "channel": "rain_mm",
                        "start_utc": g_start.strftime("%Y-%m-%d %H:%M"),
                        "end_utc": g_end.strftime("%Y-%m-%d %H:%M"),
                        "issue": "rain gauge blockage",
                        "action": "exclude",
                        "note": f"gauge blocked by debris during regional storm (recorded {station_storm_tot:.1f} mm vs {peer_storm_tot:.1f} mm peer median)",
                        "observed_rain": station_storm_tot,
                        "peer_median_rain": peer_storm_tot,
                    })
                    
        # 2. Maintenance cleaning flush artifact detection
        # Rolling 3-interval (30 min) sum of rain
        target_rain = r_df[sid]
        roll_burst = target_rain.rolling(3).sum()
        peers_burst = r_df.drop(columns=[sid]).rolling(3).sum().median(axis=1)
        
        # Flush condition: massive burst on target station while peers have zero rain
        flush_hits = roll_burst[(roll_burst >= min_flush_rate_mm) & (peers_burst == 0.0)]
        if not flush_hits.empty:
            peak_ts = flush_hits.idxmax()
            start_ts = peak_ts - pd.Timedelta(minutes=20)
            end_ts = peak_ts
            burst_tot = round(float(target_rain.loc[start_ts:end_ts].sum()), 1)
            
            records.append({
                "station_id": sid,
                "channel": "rain_mm",
                "start_utc": start_ts.strftime("%Y-%m-%d %H:%M"),
                "end_utc": end_ts.strftime("%Y-%m-%d %H:%M"),
                "issue": "rain gauge maintenance flush",
                "action": "exclude",
                "note": f"artificial rain dump of {burst_tot} mm in 30 min while network is dry; bucket tipped during cleaning",
                "flush_rain_mm": burst_tot,
            })
            
    return records
