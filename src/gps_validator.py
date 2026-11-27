"""
GPS and NMEA Validation Module.
Provides NMEA 0183 sentence parsing, XOR checksum validation, fix quality checking,
coordinate discrepancy detection via Haversine distance, and dynamic clock offset detection and correction.
"""

import math
from typing import Dict, List, Optional, Tuple, Any
import pandas as pd
import numpy as np


def validate_nmea_checksum(sentence: str) -> bool:
    """
    Validates standard NMEA 0183 checksum (XOR of characters between '$' and '*').
    
    Args:
        sentence: Raw NMEA sentence string (e.g. '$GPRMC,...*7F').
        
    Returns:
        True if checksum matches or if format is valid, False otherwise.
    """
    sentence = sentence.strip()
    if not sentence.startswith("$") or "*" not in sentence:
        return False
        
    try:
        content, hex_csum = sentence[1:].split("*", 1)
        calc = 0
        for ch in content:
            calc ^= ord(ch)
        expected = int(hex_csum[:2], 16)
        return calc == expected
    except Exception:
        return False


def parse_nmea_coordinate(raw_coord: str, direction: str, is_latitude: bool) -> Optional[float]:
    """
    Parses NMEA coordinate format (DDMM.MMMM or DDDMM.MMMM) to decimal degrees.
    
    Args:
        raw_coord: String representation (e.g., '3945.2362' or '10453.7431').
        direction: Cardinal direction ('N', 'S', 'E', 'W').
        is_latitude: True if latitude (2 degree digits), False if longitude (3 degree digits).
        
    Returns:
        Decimal degrees as float, or None if invalid.
    """
    if not raw_coord or not direction:
        return None
    try:
        split_idx = 2 if is_latitude else 3
        degrees = float(raw_coord[:split_idx])
        minutes = float(raw_coord[split_idx:])
        dec_deg = degrees + minutes / 60.0
        if direction.upper() in ("S", "W"):
            dec_deg = -dec_deg
        return dec_deg
    except Exception:
        return None


def parse_nmea_sentence(sentence: str) -> Optional[Dict[str, Any]]:
    """
    Parses a single NMEA sentence ($GPRMC or $GPGGA).
    
    Returns:
        Dictionary with parsed fields, or None if unsupported / malformed.
    """
    sentence = sentence.strip()
    csum_valid = validate_nmea_checksum(sentence)
    
    clean_sent = sentence.split("*")[0]
    parts = clean_sent.split(",")
    if not parts or not parts[0].startswith("$GP"):
        return None
        
    stype = parts[0]
    result: Dict[str, Any] = {
        "raw": sentence,
        "type": stype,
        "checksum_valid": csum_valid,
        "is_valid_fix": False,
        "lat": None,
        "lon": None,
        "utc_time": None,
        "utc_date": None,
        "altitude_m": None,
    }
    
    if stype == "$GPRMC":
        # $GPRMC,hhmmss.ss,A,llll.ll,a,yyyyy.yy,a,x.x,x.x,ddmmyy,,,a*hh
        if len(parts) >= 10:
            result["utc_time"] = parts[1]
            status = parts[2].upper()
            result["is_valid_fix"] = (status == "A")
            result["lat"] = parse_nmea_coordinate(parts[3], parts[4], is_latitude=True)
            result["lon"] = parse_nmea_coordinate(parts[5], parts[6], is_latitude=False)
            result["utc_date"] = parts[9]
            return result
            
    elif stype == "$GPGGA":
        # $GPGGA,hhmmss.ss,llll.ll,a,yyyyy.yy,a,x,xx,x.x,x.x,M,x.x,M,x.x,xxxx*hh
        if len(parts) >= 10:
            result["utc_time"] = parts[1]
            result["lat"] = parse_nmea_coordinate(parts[2], parts[3], is_latitude=True)
            result["lon"] = parse_nmea_coordinate(parts[4], parts[5], is_latitude=False)
            try:
                quality = int(parts[6])
                result["is_valid_fix"] = quality in (1, 2, 4, 5)
            except ValueError:
                result["is_valid_fix"] = False
            try:
                result["altitude_m"] = float(parts[9])
            except ValueError:
                pass
            return result
            
    return None


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Computes the great-circle distance between two points on Earth in kilometers.
    """
    radius = 6371.0  # Earth radius in km
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (math.sin(delta_phi / 2.0) ** 2 +
         math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return radius * c


def detect_coordinate_discrepancy(
    station_meta: pd.Series,
    gps_sentences: List[Tuple[str, str]],
    threshold_km: float = 1.0
) -> Optional[Dict[str, Any]]:
    """
    Dynamically compares metadata coordinates against valid GPS fixes.
    
    Args:
        station_meta: Row from stations.csv containing 'lat' and 'lon'.
        gps_sentences: List of (logger_ts, sentence).
        threshold_km: Minimum distance discrepancy in km to flag (default 1.0 km).
        
    Returns:
        Dictionary with discrepancy details if detected, else None.
    """
    meta_lat = float(station_meta["lat"])
    meta_lon = float(station_meta["lon"])
    
    valid_lats = []
    valid_lons = []
    
    for _, sent in gps_sentences:
        parsed = parse_nmea_sentence(sent)
        if parsed and parsed["checksum_valid"] and parsed["is_valid_fix"]:
            if parsed["lat"] is not None and parsed["lon"] is not None:
                valid_lats.append(parsed["lat"])
                valid_lons.append(parsed["lon"])
                
    if not valid_lats:
        return None
        
    gps_lat = float(np.median(valid_lats))
    gps_lon = float(np.median(valid_lons))
    
    dist_km = haversine_distance_km(meta_lat, meta_lon, gps_lat, gps_lon)
    if dist_km > threshold_km:
        return {
            "station_id": station_meta["station_id"],
            "meta_lat": meta_lat,
            "meta_lon": meta_lon,
            "gps_lat": round(gps_lat, 4),
            "gps_lon": round(gps_lon, 4),
            "discrepancy_km": round(dist_km, 2),
            "num_fixes": len(valid_lats),
        }
    return None


def detect_clock_offsets(
    gps_sentences: List[Tuple[str, str]],
    min_jump_seconds: float = 300.0,
    tolerance_seconds: float = 60.0
) -> List[Dict[str, Any]]:
    """
    Dynamically detects step clock jumps and systematic offsets by comparing
    logger timestamps to GPS UTC timestamps extracted from valid NMEA sentences.
    Preserves sequential file arrival order to handle non-monotonic logger clock resets.
    
    Args:
        gps_sentences: List of (logger_ts, raw_sentence) tuples.
        min_jump_seconds: Minimum threshold in seconds to consider a step jump (default 300s = 5 min).
        tolerance_seconds: Threshold for normal drift vs systematic offset (default 60s).
        
    Returns:
        List of detected offset regimes / jump segments.
    """
    records = []
    for logger_ts, sent in gps_sentences:
        parsed = parse_nmea_sentence(sent)
        if not parsed or not parsed["checksum_valid"] or not parsed["is_valid_fix"]:
            continue
        if parsed["type"] == "$GPRMC" and parsed["utc_time"] and parsed["utc_date"]:
            try:
                ds = str(parsed["utc_date"])
                ut = str(parsed["utc_time"]).split(".")[0].zfill(6)
                if len(ds) == 6 and len(ut) >= 6:
                    gps_dt = pd.to_datetime(
                        f"20{ds[4:6]}-{ds[2:4]}-{ds[:2]} {ut[:2]}:{ut[2:4]}:{ut[4:6]}"
                    )
                    log_dt = pd.to_datetime(logger_ts)
                    diff_sec = (log_dt - gps_dt).total_seconds()
                    records.append({
                        "logger_dt": log_dt,
                        "gps_utc_dt": gps_dt,
                        "diff_sec": diff_sec,
                    })
            except Exception:
                continue

    if not records:
        return []

    # Keep sequential file arrival order to accurately observe hardware timeline
    df = pd.DataFrame(records)
    
    initial_offset = df["diff_sec"].iloc[0]
    baseline = 0.0 if abs(initial_offset) < tolerance_seconds else initial_offset
    
    offset_segments = []
    in_jump = False
    jump_start_idx = None
    
    for i in range(len(df)):
        cur_diff = df.loc[i, "diff_sec"]
        is_abnormal = abs(cur_diff - baseline) >= min_jump_seconds
        
        if is_abnormal and not in_jump:
            in_jump = True
            jump_start_idx = i
        elif not is_abnormal and in_jump:
            sub_df = df.iloc[jump_start_idx:i]
            med_offset = float(np.median(sub_df["diff_sec"]))
            # If the offset is within 5 seconds of an exact minute, snap to minute for interval alignment
            nearest_min_sec = round(med_offset / 60.0) * 60.0
            if abs(med_offset - nearest_min_sec) <= 5.0:
                aligned_offset = nearest_min_sec
            else:
                aligned_offset = med_offset

            offset_segments.append({
                "start_logger": sub_df["logger_dt"].min().strftime("%Y-%m-%d %H:%M"),
                "end_logger": sub_df["logger_dt"].max().strftime("%Y-%m-%d %H:%M"),
                "start_gps_utc": sub_df["gps_utc_dt"].min().strftime("%Y-%m-%d %H:%M"),
                "end_gps_utc": sub_df["gps_utc_dt"].max().strftime("%Y-%m-%d %H:%M"),
                "offset_seconds": aligned_offset,
                "raw_median_offset": med_offset,
                "offset_hours": round(aligned_offset / 3600.0, 2),
                "num_gps_points": len(sub_df),
            })
            in_jump = False
            jump_start_idx = None
            
    if in_jump and jump_start_idx is not None:
        sub_df = df.iloc[jump_start_idx:]
        med_offset = float(np.median(sub_df["diff_sec"]))
        nearest_min_sec = round(med_offset / 60.0) * 60.0
        if abs(med_offset - nearest_min_sec) <= 5.0:
            aligned_offset = nearest_min_sec
        else:
            aligned_offset = med_offset

        offset_segments.append({
            "start_logger": sub_df["logger_dt"].min().strftime("%Y-%m-%d %H:%M"),
            "end_logger": sub_df["logger_dt"].max().strftime("%Y-%m-%d %H:%M"),
            "start_gps_utc": sub_df["gps_utc_dt"].min().strftime("%Y-%m-%d %H:%M"),
            "end_gps_utc": sub_df["gps_utc_dt"].max().strftime("%Y-%m-%d %H:%M"),
            "offset_seconds": aligned_offset,
            "raw_median_offset": med_offset,
            "offset_hours": round(aligned_offset / 3600.0, 2),
            "num_gps_points": len(sub_df),
        })
        
    return offset_segments


def apply_clock_corrections(
    data_df: pd.DataFrame,
    offset_segments: List[Dict[str, Any]]
) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """
    Dynamically applies clock corrections to station time-series data.
    Detects non-monotonic backward timestamp drops in the data stream
    that corroborate clock resets and shifts.
    
    True UTC time = logger_time - offset_seconds.
    
    Args:
        data_df: pd.DataFrame with 'parsed_dt' and 'timestamp_utc'.
        offset_segments: Output from detect_clock_offsets.
        
    Returns:
        Tuple of (corrected_df, correction_metadata_records).
    """
    df = data_df.copy()
    df["raw_timestamp_utc"] = df["timestamp_utc"]
    df["is_time_corrected"] = False
    
    corrections = []
    
    for seg in offset_segments:
        offset_sec = seg["offset_seconds"]
        
        # Check for non-monotonic backward drops in time
        drops = df.index[df["parsed_dt"].diff() < pd.Timedelta(0)].tolist()
        
        if drops:
            # Drop found: logger stepped back in time
            drop_idx = drops[0]
            mask = df.index >= drop_idx
        else:
            start_ts = pd.to_datetime(seg["start_logger"])
            if seg == offset_segments[-1]:
                mask = df["parsed_dt"] >= start_ts
            else:
                end_ts = pd.to_datetime(seg["end_logger"])
                mask = (df["parsed_dt"] >= start_ts) & (df["parsed_dt"] <= end_ts)
                
        if mask.any():
            # True UTC = logger_time - offset_seconds
            # E.g., if offset is -21600s (-6h), subtract -21600s => adds +6 hours
            df.loc[mask, "parsed_dt"] = df.loc[mask, "parsed_dt"] - pd.to_timedelta(offset_sec, unit="s")
            df.loc[mask, "timestamp_utc"] = df.loc[mask, "parsed_dt"].dt.strftime("%Y-%m-%d %H:%M")
            df.loc[mask, "is_time_corrected"] = True
            
            corrections.append({
                "start_utc": seg.get("start_gps_utc", seg["start_logger"]),
                "end_utc": df.loc[mask, "parsed_dt"].max().strftime("%Y-%m-%d %H:%M"),
                "offset_seconds": offset_sec,
                "offset_hours": seg["offset_hours"],
                "num_rows_corrected": int(mask.sum()),
            })
            
    return df, corrections
