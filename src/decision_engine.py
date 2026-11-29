"""
Decision Engine Module.
Coordinates ingestion, GPS validation, physical/structural checks, statistical detection,
and contextual cross-station checks. Resolves overlapping flags, merges consecutive intervals,
and formats the final flags.csv according to the strict specification.
"""

import os
from typing import Dict, List, Optional, Tuple, Any
import pandas as pd
import numpy as np

from src.ingestion import load_stations, load_all_data, load_all_gps, load_station_data, load_station_gps
from src.gps_validator import detect_coordinate_discrepancy, detect_clock_offsets, apply_clock_corrections
from src.physical_checks import (
    detect_missing_intervals,
    detect_duplicate_uploads,
    check_physical_limits,
    check_elevation_physical_consistency,
)
from src.statistical_checks import (
    detect_frozen_sensors,
    detect_isolated_spikes,
    detect_humidity_saturation,
)
from src.contextual_checks import (
    detect_pressure_calibration_shifts,
    detect_wind_scaling_discrepancies,
    detect_rainfall_inconsistencies,
)


REQUIRED_FLAGS_COLUMNS = [
    "station_id",
    "channel",
    "start_utc",
    "end_utc",
    "issue",
    "action",
    "note",
]


def resolve_and_merge_flags(raw_flags: List[Dict[str, Any]]) -> pd.DataFrame:
    """
    Normalizes, merges, and formats anomaly flags into the required flags.csv schema.
    
    Rules:
    - Merges overlapping or contiguous intervals for the same station, channel, and action.
    - Subsumes sub-interval flags when a wider overarching anomaly covers the same period.
    - Resolves isolated spike corrections over redundant single-point out-of-bounds flags.
    - Ensures strict YYYY-MM-DD HH:MM formatting.
    """
    if not raw_flags:
        return pd.DataFrame(columns=REQUIRED_FLAGS_COLUMNS)
        
    df_flags = pd.DataFrame(raw_flags)
    
    for col in REQUIRED_FLAGS_COLUMNS:
        if col not in df_flags.columns:
            df_flags[col] = ""
            
    df_flags["dt_start"] = pd.to_datetime(df_flags["start_utc"], errors="coerce")
    df_flags["dt_end"] = pd.to_datetime(df_flags["end_utc"], errors="coerce")
    
    # 1. Resolve spike corrections over boundary exclusions for the same single timestamp
    spikes = df_flags[(df_flags["issue"] == "isolated spike") & (df_flags["action"] == "correct")]
    if not spikes.empty:
        drop_indices = []
        for _, spk in spikes.iterrows():
            mask = (
                (df_flags["station_id"] == spk["station_id"]) &
                (df_flags["channel"] == spk["channel"]) &
                (df_flags["dt_start"] == spk["dt_start"]) &
                (df_flags["dt_end"] == spk["dt_end"]) &
                (df_flags["issue"] != "isolated spike")
            )
            drop_indices.extend(df_flags[mask].index.tolist())
        if drop_indices:
            df_flags = df_flags.drop(index=list(set(drop_indices))).reset_index(drop=True)
            
    # 2. Subsume sub-interval flags contained within wider flags of the same station, channel, and action
    # e.g., humidity saturation (exclude) subsumes single-interval 101% flags (exclude) within it
    drop_sub_indices = []
    for sid in df_flags["station_id"].unique():
        s_df = df_flags[df_flags["station_id"] == sid]
        for ch in s_df["channel"].unique():
            ch_df = s_df[s_df["channel"] == ch]
            # Only exclusion/fault flags can subsume other exclusion flags
            wide = ch_df[ch_df["action"] == "exclude"]
            for _, w_row in wide.iterrows():
                contained = ch_df[
                    (ch_df["action"] == "exclude") &
                    (ch_df["dt_start"] >= w_row["dt_start"]) &
                    (ch_df["dt_end"] <= w_row["dt_end"]) &
                    (ch_df.index != w_row.name) &
                    ((w_row["dt_end"] - w_row["dt_start"]) > (ch_df["dt_end"] - ch_df["dt_start"]))
                ]
                drop_sub_indices.extend(contained.index.tolist())
                
    if drop_sub_indices:
        df_flags = df_flags.drop(index=list(set(drop_sub_indices))).reset_index(drop=True)
        
    # 3. Merge contiguous / overlapping intervals of the same issue
    df_flags = df_flags.sort_values(["station_id", "channel", "dt_start"]).reset_index(drop=True)
    merged_rows = []
    grouped = df_flags.groupby(["station_id", "channel", "action", "issue"], sort=False)
    
    for (sid, channel, action, issue), group in grouped:
        cur_row = None
        for _, row in group.iterrows():
            if cur_row is None:
                cur_row = row.to_dict()
                continue
                
            if row["dt_start"] <= cur_row["dt_end"] + pd.Timedelta(minutes=30):
                if row["dt_end"] > cur_row["dt_end"]:
                    cur_row["dt_end"] = row["dt_end"]
                    cur_row["end_utc"] = row["end_utc"]
            else:
                merged_rows.append(cur_row)
                cur_row = row.to_dict()
                
        if cur_row is not None:
            merged_rows.append(cur_row)
            
    out_df = pd.DataFrame(merged_rows)
    out_df = out_df.sort_values(["station_id", "start_utc", "channel"]).reset_index(drop=True)
    return out_df[REQUIRED_FLAGS_COLUMNS]


def run_quality_control_pipeline(pack_path: str) -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    """
    Runs the complete 8-phase quality control pipeline on a data pack directory.
    
    Args:
        pack_path: Path to the data pack folder containing stations.csv, data/, gps/.
        
    Returns:
        Tuple of (flags_df, cleaned_station_dfs).
    """
    stations = load_stations(pack_path)
    all_data = load_all_data(pack_path)
    all_gps = load_all_gps(pack_path)
    
    raw_flags: List[Dict[str, Any]] = []
    
    # ----------------------------------------------------
    # PHASE 2: GPS, Metadata & Clock Offset Checks
    # ----------------------------------------------------
    time_corrected_data: Dict[str, pd.DataFrame] = {}
    
    for sid, df in all_data.items():
        # Check coordinate discrepancies
        gps_sentences = all_gps.get(sid, [])
        if sid in stations.index and gps_sentences:
            coord_disc = detect_coordinate_discrepancy(stations.loc[sid], gps_sentences, threshold_km=1.0)
            if coord_disc:
                start_ts = df["parsed_dt"].min().strftime("%Y-%m-%d %H:%M")
                end_ts = df["parsed_dt"].max().strftime("%Y-%m-%d %H:%M")
                raw_flags.append({
                    "station_id": sid,
                    "channel": "metadata",
                    "start_utc": start_ts,
                    "end_utc": end_ts,
                    "issue": "coordinate mismatch",
                    "action": "correct",
                    "note": f"install sheet lat {coord_disc['meta_lat']} differs by {coord_disc['discrepancy_km']} km from GPS lat {coord_disc['gps_lat']}; correct metadata to GPS",
                })
                
        # Detect and correct clock offsets
        offsets = detect_clock_offsets(gps_sentences)
        if offsets:
            df_corrected, corr_records = apply_clock_corrections(df, offsets)
            time_corrected_data[sid] = df_corrected
            for c in corr_records:
                raw_flags.append({
                    "station_id": sid,
                    "channel": "metadata",
                    "start_utc": c["start_utc"],
                    "end_utc": c["end_utc"],
                    "issue": "clock rollback offset",
                    "action": "correct",
                    "note": f"clock offset of {c['offset_hours']:+.1f}h detected from GPS; corrected timestamps by subtracting offset",
                })
        else:
            time_corrected_data[sid] = df.copy()

    # ----------------------------------------------------
    # PHASE 3: Structural & Physical Limits Checks
    # ----------------------------------------------------
    deduplicated_data: Dict[str, pd.DataFrame] = {}
    
    # Overall network expected time grid
    network_min_dt = min(df["parsed_dt"].min() for df in time_corrected_data.values())
    network_max_dt = max(df["parsed_dt"].max() for df in time_corrected_data.values())
    
    for sid, df in time_corrected_data.items():
        # Deduplicate after clock correction
        clean_df, dup_flags = detect_duplicate_uploads(df, station_id=sid)
        deduplicated_data[sid] = clean_df
        raw_flags.extend(dup_flags)
        
        # Missing telemetry intervals
        gap_flags = detect_missing_intervals(
            clean_df,
            station_id=sid,
            expected_start=network_min_dt,
            expected_end=network_max_dt
        )
        raw_flags.extend(gap_flags)
        
        # Physical / WMO bounds checks
        meta_row = stations.loc[sid] if sid in stations.index else None
        oob_flags = check_physical_limits(clean_df, station_meta=meta_row)
        raw_flags.extend(oob_flags)

    # Elevation physical consistency (Lapse rate & barometric consistency)
    elev_flags = check_elevation_physical_consistency(stations, deduplicated_data)
    raw_flags.extend(elev_flags)

    # ----------------------------------------------------
    # PHASE 4: Statistical Checks (Spikes, Frozen, Saturation)
    # ----------------------------------------------------
    interpolated_data: Dict[str, pd.DataFrame] = {}
    
    for sid, df in deduplicated_data.items():
        # Isolated hardware spikes (with linear interpolation)
        clean_df, spike_flags = detect_isolated_spikes(df, station_id=sid)
        interpolated_data[sid] = clean_df
        raw_flags.extend(spike_flags)
        
        # Frozen sensors
        frozen_flags = detect_frozen_sensors(clean_df, station_id=sid)
        raw_flags.extend(frozen_flags)
        
        # Humidity saturation
        sat_flags = detect_humidity_saturation(clean_df, station_id=sid)
        raw_flags.extend(sat_flags)

    # ----------------------------------------------------
    # PHASE 5: Advanced Contextual & Cross-Station Checks
    # ----------------------------------------------------
    press_shifts = detect_pressure_calibration_shifts(stations, interpolated_data)
    raw_flags.extend(press_shifts)
    
    wind_shifts = detect_wind_scaling_discrepancies(stations, interpolated_data)
    raw_flags.extend(wind_shifts)
    
    rain_flags = detect_rainfall_inconsistencies(interpolated_data)
    raw_flags.extend(rain_flags)

    # ----------------------------------------------------
    # PHASE 6: Resolution & Final Flags Generation
    # ----------------------------------------------------
    flags_df = resolve_and_merge_flags(raw_flags)
    return flags_df, interpolated_data


def generate_flags_csv(pack_path: str, output_path: str = "flags.csv") -> pd.DataFrame:
    """
    Executes the quality control pipeline and writes flags.csv into output_path.
    
    Args:
        pack_path: Path to the data pack folder.
        output_path: Path to write flags.csv (default: 'flags.csv').
        
    Returns:
        The generated flags DataFrame.
    """
    flags_df, _ = run_quality_control_pipeline(pack_path)
    flags_df.to_csv(output_path, index=False)
    return flags_df
