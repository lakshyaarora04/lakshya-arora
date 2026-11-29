"""
Tests for Statistical Anomaly Detection Module.
"""
import pytest
import pandas as pd
import numpy as np
from src.ingestion import load_station_data, load_station_gps
from src.gps_validator import detect_clock_offsets, apply_clock_corrections
from src.physical_checks import detect_duplicate_uploads
from src.statistical_checks import (
    detect_frozen_sensors,
    detect_isolated_spikes,
    detect_humidity_saturation,
)

DATA_PACK = "/Users/deepakarora/Desktop/aeron_systems_lakshya_arora/ridgeline_data_pack (2)"


def test_detect_frozen_sensors_on_s03():
    df_s03 = load_station_data(DATA_PACK, "S03")
    frozen = detect_frozen_sensors(df_s03, min_consecutive_intervals=36)
    
    temp_frozen = [f for f in frozen if f["channel"] == "temp_c"]
    assert len(temp_frozen) == 1
    s03_flat = temp_frozen[0]
    assert s03_flat["station_id"] == "S03"
    assert s03_flat["frozen_value"] == 6.5
    assert s03_flat["num_intervals"] == 481
    assert s03_flat["start_utc"] == "2025-03-18 06:00"
    assert s03_flat["end_utc"] == "2025-03-21 14:00"
    assert s03_flat["action"] == "exclude"


def test_detect_isolated_spikes_on_s03():
    df_s03 = load_station_data(DATA_PACK, "S03")
    clean_df, spikes = detect_isolated_spikes(df_s03)
    
    assert len(spikes) == 4
    spike_dates = [s["start_utc"] for s in spikes]
    assert "2025-03-05 14:20" in spike_dates
    assert "2025-03-12 03:40" in spike_dates
    assert "2025-04-02 22:10" in spike_dates
    assert "2025-04-08 09:50" in spike_dates
    
    # Check that interpolated values are reasonable
    for s in spikes:
        assert s["action"] == "correct"
        assert -10.0 <= s["corrected_value"] <= 30.0


def test_no_false_positive_spikes_on_normal_stations():
    for sid in ["S01", "S02", "S04", "S07"]:
        df = load_station_data(DATA_PACK, sid)
        _, spikes = detect_isolated_spikes(df)
        assert len(spikes) == 0, f"False positive spikes on {sid}: {spikes}"


def test_detect_humidity_saturation_on_s05():
    df_s05 = load_station_data(DATA_PACK, "S05")
    sat = detect_humidity_saturation(df_s05, min_duration_hours=12.0)
    
    assert len(sat) >= 1
    s05_sat = sat[0]
    assert s05_sat["station_id"] == "S05"
    assert s05_sat["channel"] == "rh_pct"
    assert s05_sat["action"] == "exclude"
    assert "2025-03-07" in s05_sat["start_utc"]
    assert s05_sat["duration_hours"] > 24.0


def test_frozen_calm_wind_not_flagged():
    # Synthetic test where wind is 0 for 50 intervals (calm night/day)
    dts = pd.date_range("2025-03-01 00:00", periods=50, freq="10min")
    df = pd.DataFrame({
        "parsed_dt": dts,
        "wind_kmh": [0.0] * 50,
        "station_id": "TEST",
    })
    frozen = detect_frozen_sensors(df, channels=["wind_kmh"], min_consecutive_intervals=20)
    assert len(frozen) == 0
