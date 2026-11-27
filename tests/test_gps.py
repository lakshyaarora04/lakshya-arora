"""
Tests for GPS Validation, Coordinate Discrepancy, and Clock Offset Detection.
"""
import pytest
import pandas as pd
import numpy as np
from src.ingestion import load_stations, load_station_gps, load_station_data
from src.gps_validator import (
    validate_nmea_checksum,
    parse_nmea_coordinate,
    parse_nmea_sentence,
    haversine_distance_km,
    detect_coordinate_discrepancy,
    detect_clock_offsets,
    apply_clock_corrections,
)

DATA_PACK = "/Users/deepakarora/Desktop/aeron_systems_lakshya_arora/ridgeline_data_pack (2)"


def test_validate_nmea_checksum():
    # Valid GPRMC sentence
    valid_sentence = "$GPRMC,000000.00,A,3953.6752,N,10533.8904,W,0.0,0.0,010325,,,A*42"
    assert validate_nmea_checksum(valid_sentence) is True
    
    # Corrupted sentence (tampered byte)
    corrupted_sentence = "$GPRMC,000000.00,A,3953.6752,N,10533.8904,W,0.0,0.0,010325,,,A*43"
    assert validate_nmea_checksum(corrupted_sentence) is False
    
    # Invalid format without checksum
    assert validate_nmea_checksum("INVALID_SENTENCE") is False


def test_parse_nmea_coordinate():
    # 3953.6752 N -> 39 + 53.6752/60 = 39.89458666...
    lat = parse_nmea_coordinate("3953.6752", "N", is_latitude=True)
    assert lat is not None
    assert pytest.approx(lat, abs=0.0001) == 39.8946
    
    # 10533.8904 W -> -(105 + 33.8904/60) = -105.56484
    lon = parse_nmea_coordinate("10533.8904", "W", is_latitude=False)
    assert lon is not None
    assert pytest.approx(lon, abs=0.0001) == -105.5648


def test_parse_nmea_sentence():
    sentence = "$GPRMC,123456.00,A,4002.1083,N,10513.8438,W,0.0,0.0,010325,,,A*4C"
    parsed = parse_nmea_sentence(sentence)
    assert parsed is not None
    assert parsed["type"] == "$GPRMC"
    assert parsed["is_valid_fix"] is True
    assert pytest.approx(parsed["lat"], abs=0.001) == 40.0351
    assert pytest.approx(parsed["lon"], abs=0.001) == -105.2307


def test_haversine_distance():
    # Distance between Boulder (40.0150, -105.2705) and Denver (39.7392, -104.9903) ~ 39 km
    dist = haversine_distance_km(40.0150, -105.2705, 39.7392, -104.9903)
    assert 38.0 < dist < 42.0


def test_coordinate_discrepancy_on_data_pack():
    stations = load_stations(DATA_PACK)
    
    # S05 should have a ~20 km discrepancy
    gps_s05 = load_station_gps(DATA_PACK, "S05")
    disc_s05 = detect_coordinate_discrepancy(stations.loc["S05"], gps_s05, threshold_km=1.0)
    assert disc_s05 is not None
    assert disc_s05["station_id"] == "S05"
    assert disc_s05["discrepancy_km"] > 15.0
    assert pytest.approx(disc_s05["gps_lat"], abs=0.01) == 39.754
    
    # S01 should NOT have any coordinate discrepancy
    gps_s01 = load_station_gps(DATA_PACK, "S01")
    disc_s01 = detect_coordinate_discrepancy(stations.loc["S01"], gps_s01, threshold_km=1.0)
    assert disc_s01 is None


def test_clock_offset_detection_and_correction_on_s06():
    gps_s06 = load_station_gps(DATA_PACK, "S06")
    offsets = detect_clock_offsets(gps_s06)
    
    # S06 must dynamically detect the 6-hour rollback (-21600 seconds)
    assert len(offsets) == 1
    s06_jump = offsets[0]
    assert s06_jump["offset_hours"] == -6.0
    assert s06_jump["offset_seconds"] == -21600.0
    assert "2025-03-24" in s06_jump["start_logger"]
    
    # Test correction on S06 data
    df_s06 = load_station_data(DATA_PACK, "S06")
    df_corr, records = apply_clock_corrections(df_s06, offsets)
    
    assert len(records) == 1
    # Check that timestamps after the jump are shifted forward by 6 hours
    jump_mask = df_corr["is_time_corrected"]
    assert jump_mask.sum() > 0
    
    # Verify the last record is now 2025-04-11 23:50 instead of 17:50
    assert df_corr["parsed_dt"].max() == pd.to_datetime("2025-04-11 23:50:00")


def test_no_false_positive_clock_jump_on_other_stations():
    # Verify all other stations do NOT trigger clock jumps
    for sid in ["S01", "S02", "S03", "S04", "S05", "S07", "S08"]:
        gps = load_station_gps(DATA_PACK, sid)
        offsets = detect_clock_offsets(gps)
        assert len(offsets) == 0, f"False positive clock offset detected on {sid}: {offsets}"
