"""
Tests for Physical and Structural Checks Module.
"""
import pytest
import pandas as pd
import numpy as np
from src.ingestion import load_stations, load_station_data, load_station_gps, load_all_data, load_all_gps
from src.gps_validator import detect_clock_offsets, apply_clock_corrections
from src.physical_checks import (
    detect_missing_intervals,
    detect_duplicate_uploads,
    check_physical_limits,
    calculate_standard_pressure,
    check_elevation_physical_consistency,
)

DATA_PACK = "/Users/deepakarora/Desktop/aeron_systems_lakshya_arora/ridgeline_data_pack (2)"


def test_detect_missing_intervals_synthetic():
    dts = pd.date_range("2025-03-01 00:00", "2025-03-01 02:00", freq="10min")
    # Drop 3 intervals in the middle (00:30, 00:40, 00:50)
    dts_with_gap = dts.drop([dts[3], dts[4], dts[5]])
    df = pd.DataFrame({"parsed_dt": dts_with_gap, "timestamp_utc": dts_with_gap.strftime("%Y-%m-%d %H:%M"), "station_id": "TEST"})
    
    gaps = detect_missing_intervals(df, interval_min=10)
    assert len(gaps) == 1
    assert gaps[0]["num_missing"] == 3
    assert gaps[0]["start_utc"] == "2025-03-01 00:30"
    assert gaps[0]["end_utc"] == "2025-03-01 00:50"


def test_detect_missing_intervals_on_s08():
    df_s08 = load_station_data(DATA_PACK, "S08")
    expected_start = pd.to_datetime("2025-03-01 00:00:00")
    expected_end = pd.to_datetime("2025-04-11 23:50:00")
    
    # S08 has duplicates, deduplicate first
    df_s08_clean, _ = detect_duplicate_uploads(df_s08)
    
    gaps = detect_missing_intervals(df_s08_clean, expected_start=expected_start, expected_end=expected_end)
    assert len(gaps) == 1
    s08_gap = gaps[0]
    assert s08_gap["station_id"] == "S08"
    assert s08_gap["num_missing"] == 214
    assert s08_gap["start_utc"] == "2025-03-16 14:00"
    assert s08_gap["end_utc"] == "2025-03-18 01:30"
    assert s08_gap["action"] == "exclude"


def test_detect_duplicate_uploads_on_s08():
    df_s08 = load_station_data(DATA_PACK, "S08")
    clean_df, dup_records = detect_duplicate_uploads(df_s08)
    
    assert len(dup_records) == 1
    s08_dup = dup_records[0]
    assert s08_dup["station_id"] == "S08"
    assert s08_dup["num_duplicates"] == 144
    assert s08_dup["start_utc"] == "2025-04-05 00:00"
    assert s08_dup["end_utc"] == "2025-04-05 23:50"
    assert s08_dup["action"] == "exclude"
    assert len(clean_df) == len(df_s08) - 144


def test_no_false_duplicates_on_s06_after_clock_correction():
    # S06 had clock rollback causing 36 apparent duplicates
    # Once corrected, it must have 0 duplicates!
    df_s06 = load_station_data(DATA_PACK, "S06")
    gps_s06 = load_station_gps(DATA_PACK, "S06")
    offsets = detect_clock_offsets(gps_s06)
    
    df_s06_corr, _ = apply_clock_corrections(df_s06, offsets)
    clean_df, dup_records = detect_duplicate_uploads(df_s06_corr)
    
    assert len(dup_records) == 0
    assert len(clean_df) == 6048


def test_check_physical_limits_rh_on_s05():
    df_s05 = load_station_data(DATA_PACK, "S05")
    stations = load_stations(DATA_PACK)
    
    oob = check_physical_limits(df_s05, stations.loc["S05"])
    rh_flags = [f for f in oob if f["channel"] == "rh_pct"]
    assert len(rh_flags) > 0
    assert all(f["action"] == "exclude" for f in rh_flags)
    assert any("exceeded 100%" in f["note"] for f in rh_flags)


def test_calculate_standard_pressure():
    # Sea level (0m) -> 1013.25 hPa
    assert pytest.approx(calculate_standard_pressure(0.0), abs=0.1) == 1013.25
    # 1500m -> ~845 hPa
    assert pytest.approx(calculate_standard_pressure(1500.0), abs=5.0) == 845.0
    # 2913m (S01) -> ~705 hPa
    assert pytest.approx(calculate_standard_pressure(2913.0), abs=10.0) == 705.0


def test_elevation_physical_consistency_s01_keep():
    stations = load_stations(DATA_PACK)
    all_data = load_all_data(DATA_PACK)
    
    records = check_elevation_physical_consistency(stations, all_data)
    s01_alpine = [r for r in records if r["station_id"] == "S01" and r["action"] == "keep"]
    assert len(s01_alpine) > 0
    assert "alpine elevation regime" in s01_alpine[0]["issue"]
