"""
Tests for Advanced Contextual Checks Module.
"""
import pytest
import pandas as pd
import numpy as np
from src.ingestion import load_stations, load_all_data, load_all_gps
from src.gps_validator import detect_clock_offsets, apply_clock_corrections
from src.physical_checks import detect_duplicate_uploads
from src.statistical_checks import detect_isolated_spikes
from src.contextual_checks import (
    detect_pressure_calibration_shifts,
    detect_wind_scaling_discrepancies,
    detect_rainfall_inconsistencies,
)

DATA_PACK = "/Users/deepakarora/Desktop/aeron_systems_lakshya_arora/ridgeline_data_pack (2)"


@pytest.fixture(scope="module")
def prepared_network():
    stations = load_stations(DATA_PACK)
    all_data = load_all_data(DATA_PACK)
    all_gps = load_all_gps(DATA_PACK)
    
    clean_data = {}
    for sid, df in all_data.items():
        offsets = detect_clock_offsets(all_gps.get(sid, []))
        df_corr, _ = apply_clock_corrections(df, offsets)
        df_clean, _ = detect_duplicate_uploads(df_corr)
        df_clean, _ = detect_isolated_spikes(df_clean)
        clean_data[sid] = df_clean
        
    return stations, clean_data


def test_pressure_calibration_shift_on_s02(prepared_network):
    stations, clean_data = prepared_network
    shifts = detect_pressure_calibration_shifts(stations, clean_data)
    
    s02_shifts = [s for s in shifts if s["station_id"] == "S02"]
    assert len(s02_shifts) == 1
    s02_shift = s02_shifts[0]
    assert s02_shift["channel"] == "pressure_hpa"
    assert "2025-03-21" in s02_shift["start_utc"] or "2025-03-22" in s02_shift["start_utc"]
    assert 5.0 <= s02_shift["offset_hpa"] <= 8.0
    assert s02_shift["action"] == "correct"


def test_no_false_positive_pressure_shifts(prepared_network):
    stations, clean_data = prepared_network
    shifts = detect_pressure_calibration_shifts(stations, clean_data)
    # Only S02 should have a persistent calibration step
    flagged_stations = [s["station_id"] for s in shifts]
    assert flagged_stations == ["S02"]


def test_wind_scaling_discrepancy_on_s07(prepared_network):
    stations, clean_data = prepared_network
    discrepancies = detect_wind_scaling_discrepancies(stations, clean_data)
    
    s07_flags = [d for d in discrepancies if d["station_id"] == "S07"]
    assert len(s07_flags) == 1
    s07_flag = s07_flags[0]
    assert s07_flag["channel"] == "wind_kmh"
    assert "2025-03-26" in s07_flag["start_utc"]
    assert 3.0 <= s07_flag["scale_factor"] <= 4.5
    assert s07_flag["action"] == "correct"


def test_no_false_positive_wind_discrepancies(prepared_network):
    stations, clean_data = prepared_network
    discrepancies = detect_wind_scaling_discrepancies(stations, clean_data)
    flagged_stations = [d["station_id"] for d in discrepancies]
    assert flagged_stations == ["S07"]


def test_rainfall_inconsistencies_on_s04(prepared_network):
    stations, clean_data = prepared_network
    rain_flags = detect_rainfall_inconsistencies(clean_data)
    
    s04_flags = [r for r in rain_flags if r["station_id"] == "S04"]
    assert len(s04_flags) >= 2
    
    # 1. Blockage flag during March 29-30 storm
    blockage = [f for f in s04_flags if f["issue"] == "rain gauge blockage"]
    assert len(blockage) == 1
    assert "2025-03-29" in blockage[0]["start_utc"]
    assert blockage[0]["action"] == "exclude"
    
    # 2. Flush artifact on April 2
    flush = [f for f in s04_flags if f["issue"] == "rain gauge maintenance flush"]
    assert len(flush) == 1
    assert "2025-04-02" in flush[0]["start_utc"]
    assert flush[0]["flush_rain_mm"] > 30.0
    assert flush[0]["action"] == "exclude"
