"""
Data Ingestion Module.
Provides dynamic discovery, loading, and schema validation for weather stations,
sensor time-series CSVs, and raw NMEA GPS telemetry files.
"""

import os
import glob
from typing import Dict, List, Optional, Tuple
import pandas as pd


EXPECTED_STATIONS_COLS = {
    "station_id": str,
    "name": str,
    "lat": float,
    "lon": float,
    "elevation_m": float,
    "installed": str,
    "logger_interval_min": int,
}

EXPECTED_DATA_COLS = {
    "timestamp_utc": str,
    "temp_c": float,
    "rh_pct": float,
    "pressure_hpa": float,
    "wind_kmh": float,
    "wind_dir_deg": float,
    "rain_mm": float,
    "ghi_wm2": float,
}


def load_stations(pack_path: str) -> pd.DataFrame:
    """
    Dynamically loads and validates stations.csv from the given data pack folder.
    
    Args:
        pack_path: Path to the data pack root directory.
        
    Returns:
        pd.DataFrame indexed by station_id.
    """
    stations_file = os.path.join(pack_path, "stations.csv")
    if not os.path.exists(stations_file):
        raise FileNotFoundError(f"stations.csv not found in {pack_path}")
    
    df = pd.read_csv(stations_file)
    
    # Validate required columns
    missing_cols = set(EXPECTED_STATIONS_COLS.keys()) - set(df.columns)
    if missing_cols:
        raise ValueError(f"stations.csv missing required columns: {missing_cols}")
    
    # Cast types safely
    for col, dtype in EXPECTED_STATIONS_COLS.items():
        if dtype in (float, int):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = df[col].astype(str)
            
    return df.set_index("station_id", drop=False)


def load_station_data(pack_path: str, station_id: str) -> pd.DataFrame:
    """
    Loads and validates data for a specific station.
    
    Args:
        pack_path: Path to the data pack root directory.
        station_id: Station identifier (e.g., 'S01').
        
    Returns:
        pd.DataFrame containing logger time-series.
    """
    file_path = os.path.join(pack_path, "data", f"{station_id}.csv")
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Data file for station {station_id} not found at {file_path}")
        
    df = pd.read_csv(file_path)
    
    # Validate columns
    missing_cols = set(EXPECTED_DATA_COLS.keys()) - set(df.columns)
    if missing_cols:
        raise ValueError(f"Data file for {station_id} missing columns: {missing_cols}")
        
    # Cast types
    for col, dtype in EXPECTED_DATA_COLS.items():
        if dtype == float:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = df[col].astype(str)
            
    # Keep track of source station
    df["station_id"] = station_id
    # Parse timestamp into a datetime series for internal calculations
    df["parsed_dt"] = pd.to_datetime(df["timestamp_utc"], errors="coerce")
    
    return df


def load_all_data(pack_path: str) -> Dict[str, pd.DataFrame]:
    """
    Dynamically discovers and loads all station CSVs in pack_path/data/*.csv.
    
    Returns:
        Dictionary mapping station_id -> pd.DataFrame.
    """
    data_dir = os.path.join(pack_path, "data")
    if not os.path.exists(data_dir):
        raise FileNotFoundError(f"data directory not found in {pack_path}")
        
    csv_files = sorted(glob.glob(os.path.join(data_dir, "*.csv")))
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in {data_dir}")
        
    station_data = {}
    for f in csv_files:
        sid = os.path.splitext(os.path.basename(f))[0]
        station_data[sid] = load_station_data(pack_path, sid)
        
    return station_data


def load_station_gps(pack_path: str, station_id: str) -> List[Tuple[str, str]]:
    """
    Loads raw NMEA sentences for a specific station.
    
    Returns:
        List of tuples: (logger_timestamp_str, raw_nmea_sentence_str)
    """
    file_path = os.path.join(pack_path, "gps", f"{station_id}.nmea")
    if not os.path.exists(file_path):
        return []
        
    records = []
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split(",", 1)
            if len(parts) == 2:
                records.append((parts[0].strip(), parts[1].strip()))
    return records


def load_all_gps(pack_path: str) -> Dict[str, List[Tuple[str, str]]]:
    """
    Dynamically discovers and loads all GPS NMEA files in pack_path/gps/*.nmea.
    
    Returns:
        Dictionary mapping station_id -> list of (logger_ts, nmea_sentence).
    """
    gps_dir = os.path.join(pack_path, "gps")
    if not os.path.exists(gps_dir):
        return {}
        
    nmea_files = sorted(glob.glob(os.path.join(gps_dir, "*.nmea")))
    gps_data = {}
    for f in nmea_files:
        sid = os.path.splitext(os.path.basename(f))[0]
        gps_data[sid] = load_station_gps(pack_path, sid)
    return gps_data
