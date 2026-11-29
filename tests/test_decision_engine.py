"""
Tests for Decision Engine, Flag Schema, and Synthetic Unseen Pack Generalization.
"""
import os
import shutil
import pytest
import pandas as pd
import numpy as np

from src.decision_engine import (
    run_quality_control_pipeline,
    generate_flags_csv,
    resolve_and_merge_flags,
    REQUIRED_FLAGS_COLUMNS,
)

DATA_PACK = "/Users/deepakarora/Desktop/aeron_systems_lakshya_arora/ridgeline_data_pack (2)"


def test_pipeline_on_data_pack(tmp_path):
    output_csv = str(tmp_path / "flags.csv")
    flags_df = generate_flags_csv(DATA_PACK, output_path=output_csv)
    
    assert os.path.exists(output_csv)
    assert list(flags_df.columns) == REQUIRED_FLAGS_COLUMNS
    assert len(flags_df) >= 10
    
    # Verify valid actions
    valid_actions = {"exclude", "correct", "keep"}
    assert set(flags_df["action"]).issubset(valid_actions)
    
    # Verify timestamps format
    for _, row in flags_df.iterrows():
        pd.to_datetime(row["start_utc"], format="%Y-%m-%d %H:%M")
        pd.to_datetime(row["end_utc"], format="%Y-%m-%d %H:%M")


def test_resolve_and_merge_flags():
    raw = [
        {
            "station_id": "S99",
            "channel": "rh_pct",
            "start_utc": "2026-05-01 10:00",
            "end_utc": "2026-05-01 12:00",
            "issue": "humidity sensor saturation",
            "action": "exclude",
            "note": "overarching saturation",
        },
        {
            "station_id": "S99",
            "channel": "rh_pct",
            "start_utc": "2026-05-01 10:30",
            "end_utc": "2026-05-01 10:40",
            "issue": "humidity exceeding physical limit",
            "action": "exclude",
            "note": "sub-interval reading",
        },
    ]
    merged = resolve_and_merge_flags(raw)
    assert len(merged) == 1
    assert merged.iloc[0]["start_utc"] == "2026-05-01 10:00"
    assert merged.iloc[0]["end_utc"] == "2026-05-01 12:00"


def test_synthetic_unseen_pack_generalization(tmp_path):
    """
    Creates a synthetic, completely unseen weather data pack (Station S99, year 2026)
    with unseen offsets and genuine storm events to test dynamic detection.
    """
    pack_dir = tmp_path / "synthetic_pack"
    data_dir = pack_dir / "data"
    gps_dir = pack_dir / "gps"
    data_dir.mkdir(parents=True)
    gps_dir.mkdir(parents=True)
    
    # 1. stations.csv
    stations_csv = pack_dir / "stations.csv"
    stations_csv.write_text(
        "station_id,name,lat,lon,elevation_m,installed,logger_interval_min\n"
        "S99,Alpine Ridge Test,41.1234,-106.1234,3100,2026-01-01,10\n"
        "S100,Valley Test,41.0000,-106.0000,1500,2026-01-01,10\n"
    )
    
    # 2. Time grid for 2026-06-01 to 2026-06-07 (7 days = 1008 intervals)
    grid = pd.date_range("2026-06-01 00:00", "2026-06-07 23:50", freq="10min")
    
    # S99 Data: Has an isolated spike at index 200, frozen temp between index 400 and 500
    temp_s99 = [15.0 + 5.0 * np.sin(i / 10.0) for i in range(len(grid))]
    temp_s99[200] = 85.0  # Isolated hardware reset spike
    for i in range(400, 500):
        temp_s99[i] = 12.0  # Frozen flatline for 100 intervals (16.7h)
        
    df_s99 = pd.DataFrame({
        "timestamp_utc": grid.strftime("%Y-%m-%d %H:%M"),
        "temp_c": temp_s99,
        "rh_pct": [40.0 + 10.0 * np.cos(i / 10.0) for i in range(len(grid))],
        "pressure_hpa": [690.0 + 2.0 * np.sin(i / 20.0) for i in range(len(grid))],
        "wind_kmh": [10.0 + 2.0 * np.cos(i / 5.0) for i in range(len(grid))],
        "wind_dir_deg": [(180.0 + i) % 360 for i in range(len(grid))],
        "rain_mm": [0.0] * len(grid),
        "ghi_wm2": [max(0.0, 500.0 * np.sin(i / 10.0)) for i in range(len(grid))],
    })
    df_s99.to_csv(data_dir / "S99.csv", index=False)
    
    # S100 Data: Normal baseline
    df_s100 = pd.DataFrame({
        "timestamp_utc": grid.strftime("%Y-%m-%d %H:%M"),
        "temp_c": [22.0 + 4.0 * np.sin(i / 10.0) for i in range(len(grid))],
        "rh_pct": [40.0 + 10.0 * np.cos(i / 10.0) for i in range(len(grid))],
        "pressure_hpa": [845.0 + 2.0 * np.sin(i / 20.0) for i in range(len(grid))],
        "wind_kmh": [8.0 + 2.0 * np.cos(i / 5.0) for i in range(len(grid))],
        "wind_dir_deg": [(180.0 + i) % 360 for i in range(len(grid))],
        "rain_mm": [0.0] * len(grid),
        "ghi_wm2": [max(0.0, 500.0 * np.sin(i / 10.0)) for i in range(len(grid))],
    })
    df_s100.to_csv(data_dir / "S100.csv", index=False)
    
    # Run pipeline on synthetic pack
    flags_out = str(tmp_path / "synthetic_flags.csv")
    flags = generate_flags_csv(str(pack_dir), output_path=flags_out)
    
    assert os.path.exists(flags_out)
    s99_flags = flags[flags["station_id"] == "S99"]
    
    # S99 should have isolated spike corrected and frozen sensor excluded on temp_c
    spike_hit = s99_flags[(s99_flags["issue"] == "isolated spike") & (s99_flags["channel"] == "temp_c")]
    assert len(spike_hit) == 1
    assert spike_hit.iloc[0]["action"] == "correct"
    
    frozen_hit = s99_flags[(s99_flags["issue"] == "frozen sensor") & (s99_flags["channel"] == "temp_c")]
    assert len(frozen_hit) == 1
    assert frozen_hit.iloc[0]["action"] == "exclude"
    
    # S99 high elevation (3100m) should be marked keep
    alpine_hit = s99_flags[s99_flags["issue"] == "alpine elevation regime"]
    assert len(alpine_hit) == 1
    assert alpine_hit.iloc[0]["action"] == "keep"
