"""
Tests for Data Ingestion Module.
"""
import os
import pytest
import pandas as pd
from src.ingestion import (
    load_stations,
    load_station_data,
    load_all_data,
    load_station_gps,
    load_all_gps,
)

DATA_PACK = "/Users/deepakarora/Desktop/aeron_systems_lakshya_arora/ridgeline_data_pack (2)"


def test_load_stations():
    stations = load_stations(DATA_PACK)
    assert len(stations) == 8
    assert "S01" in stations.index
    assert "elevation_m" in stations.columns
    assert stations.loc["S01", "elevation_m"] == 2913.0


def test_load_station_data():
    df_s01 = load_station_data(DATA_PACK, "S01")
    assert len(df_s01) == 6048
    assert "temp_c" in df_s01.columns
    assert "parsed_dt" in df_s01.columns
    assert pd.api.types.is_datetime64_any_dtype(df_s01["parsed_dt"])


def test_load_all_data():
    all_data = load_all_data(DATA_PACK)
    assert len(all_data) == 8
    assert all(isinstance(df, pd.DataFrame) for df in all_data.values())


def test_load_station_gps():
    gps_s06 = load_station_gps(DATA_PACK, "S06")
    assert len(gps_s06) > 0
    ts, sent = gps_s06[0]
    assert sent.startswith("$GP")


def test_invalid_data_pack_path():
    with pytest.raises(FileNotFoundError):
        load_stations("/non/existent/path")
