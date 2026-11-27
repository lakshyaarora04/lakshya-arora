# Ridgeline Schools Weather Network: Exploratory Data Analysis & Fault Findings

This document summarizes the comprehensive exploratory data analysis (EDA) conducted across the 8 automatic weather stations, raw NMEA GPS logs, and volunteer maintenance logs spanning the 6-week observation period (2025-03-01 00:00 UTC to 2025-04-11 23:50 UTC).

---

## 1. Network Topology and Characteristics

| Station ID | Station Name | Latitude (Sheet) | Longitude (Sheet) | Elevation (m) | Installed Date | Logger Interval |
|---|---|---|---|---|---|---|
| **S01** | Saddle Ridge Hut | 39.8946° N | -105.5649° W | 2913 | 2023-06-10 | 10 min |
| **S02** | North Mesa School | 40.0352° N | -105.2308° W | 1623 | 2022-09-01 | 10 min |
| **S03** | Valley Library | 40.1757° N | -105.1472° W | 1523 | 2022-09-01 | 10 min |
| **S04** | Foothills Community Garden | 39.7540° N | -105.1460° W | 1763 | 2023-04-15 | 10 min |
| **S05** | Eastside Rec Centre | 39.5700° N | -104.8957° W | 1644 | 2024-02-20 | 10 min |
| **S06** | South Hills Fire Station | 39.4025° N | -104.9171° W | 1891 | 2023-08-05 | 10 min |
| **S07** | Riverbend Farm | 40.5975° N | -105.0212° W | 1525 | 2022-11-12 | 10 min |
| **S08** | Plains Grange Hall | 40.3866° N | -104.7042° W | 1437 | 2024-05-30 | 10 min |

Total expected 10-minute intervals per 42 days: \( 42 \times 24 \times 6 = 6,048 \) records.

---

## 2. In-Depth Station-by-Station Findings

### S01 — Saddle Ridge Hut (High Alpine Reference)
- **Observations**: Lowest temperatures in the network (min -18.7°C, mean -3.6°C), persistent snow cover, high irradiance peaks on clear days (>1000 W/m² due to altitude and surface reflection).
- **Physical Analysis**: S01 is situated at 2,913 m elevation, ~1,400 m higher than valley stations like S03 (1,523 m). The standard environmental lapse rate of \(\Gamma \approx 6.5^\circ\text{C} / 1000\text{m}\) accounts for an expected \(\approx 9.0^\circ\text{C}\) temperature deficit, which closely aligns with the observed mean difference (\(6.25^\circ\text{C} - (-3.62^\circ\text{C}) = 9.87^\circ\text{C}\)).
- **Verdict**: Genuine severe alpine meteorological regime; must be preserved (`keep`).

### S02 — North Mesa School (Pressure Sensor Swap)
- **Maintenance Note**: *2025-03-21 S02: Pressure reading looked "a bit off" to the science teacher. Swapped the pressure board with the spare from the cupboard (around 11 am). Didnt calibrate, didnt have the kit.*
- **Physical Analysis**:
  - Baseline pressure difference relative to adjacent station S03 (elevation difference 100 m):
    - **Before 2025-03-21 11:00 UTC**: \(\Delta P = P_{\text{S02}} - P_{\text{S03}} = -9.99 \pm 0.96 \text{ hPa}\). This matches the barometric formula (\(\sim 1 \text{ hPa} / 10 \text{ m}\) at 1600 m).
    - **After 2025-03-21 11:00 UTC**: \(\Delta P = P_{\text{S02}} - P_{\text{S03}} = -3.53 \pm 1.09 \text{ hPa}\).
  - A discrete step shift of \(+6.46 \text{ hPa}\) occurred at the exact board swap time.
- **Verdict**: Pressure calibration shift (`correct` by subtracting ~6.46 hPa offset or `exclude` if uncorrectable).

### S03 — Valley Library (Isolated Hardware Spikes & Frozen Sensor)
- **Hardware Spikes**:
  - `2025-03-05 14:20 UTC`: `temp_c = -40.0°C`
  - `2025-03-12 03:40 UTC`: `temp_c = 85.0°C`
  - `2025-04-02 22:10 UTC`: `temp_c = -40.0°C`
  - `2025-04-08 09:50 UTC`: `temp_c = 85.0°C`
  - Both -40.0°C (open-circuit / zero ADC count) and 85.0°C (Dallas 1-wire DS18B20 power-on reset state) are classic single-interval electrical faults.
- **Frozen Sensor**:
  - Flatline from `2025-03-18 06:00 UTC` to `2025-03-21 14:00 UTC` (481 consecutive 10-minute intervals = 80.2 hours) at exactly `6.5°C`, while humidity and pressure continued to vary normally.
- **Verdict**: Spikes (`correct` via interpolation) and frozen interval (`exclude`).

### S04 — Foothills Community Garden (Rain Gauge Blockage & Fence Reflection)
- **Maintenance Notes**:
  - *2025-03-15 S04: Garden committee repainted the fence and the post the shield is on. Looks great, nice and white.*
  - *2025-04-02 S04: Rain gauge funnel was full of leaves and a bit of a bird nest. Cleaned it out around 10.*
- **Physical Analysis**:
  - **Precipitation Blockage**: During the regional storm from 2025-03-29 to 2025-04-01, all peer stations recorded 30–40 mm of cumulative precipitation. S04 recorded exactly `0.0 mm` due to the funnel clog.
  - **Maintenance Flush Artifact**: On 2025-04-02 at 10:00 MDT (16:10–16:30 UTC), cleaning the funnel triggered rapid bucket tipping: 11.0 mm, 11.2 mm, 11.2 mm (total 33.4 mm) during a completely dry period across the network.
  - **Fence Repainting**: Temperature comparison with S02 before and after March 15 showed a slight shift in daytime radiative balance (+0.25°C), but within normal microclimate variance.
- **Verdict**: Clogged rain period and artificial cleaning flush (`exclude`).

### S05 — Eastside Rec Centre (Metadata Error & Humidity Saturation)
- **Maintenance Note**: *2025-03-10 S05: Kids asked why the humidity says 100 all week when it's sunny.*
- **Metadata Coordinate Discrepancy**:
  - Installed sheet records latitude `39.5700° N`.
  - NMEA `$GPRMC` and `$GPGGA` sentences consistently report latitude `39.7540° N` across all valid fixes (\(\sim 20 \text{ km}\) displacement error in the sheet).
- **Humidity Saturation**:
  - Relative humidity exceeds 100% (values up to 105%) for 451 intervals.
  - S05 RH was saturated at 100–104% continuously from March 8 through March 10 despite high solar irradiance and clear sky conditions.
- **Verdict**: Metadata coordinate error (`correct` metadata to GPS fix); RH saturation (`exclude` unphysical >100% and stuck periods).

### S06 — South Hills Fire Station (Battery Outage & Clock Rollback)
- **Maintenance Note**: *2025-03-24 S06: Battery was flat after the cloudy week. Swapped battery, logger rebooted and the clock showed the right time on the screen so I left it.*
- **NMEA Clock Discrepancy**:
  - Prior to 2025-03-24 11:00 logger time, logger time and GPS UTC time were synchronized (\(\Delta t \le 2\text{s}\)).
  - At 2025-03-24 11:00:01 logger time, the GPS sentence reported `17:00:00 UTC` (\(\Delta t = -21,599\text{s} \approx -6\text{ hours}\)).
  - The volunteer saw local Mountain Daylight Time (MDT = UTC-6) on the display and did not adjust it back to UTC.
  - This 6-hour rollback caused 36 duplicate timestamps in `data/S06.csv` between 11:00 and 17:00, and shifted all subsequent timestamps 6 hours behind true UTC.
  - Solar irradiance confirms this: after March 24, GHI peaks at ~12:30 MDT (18:30 UTC), but is stamped with 12:30 logger time.
- **Verdict**: Clock shift (`correct` timestamps after reboot by adding +6 hours; resolve resulting overlapping intervals).

### S07 — Riverbend Farm (Anemometer Replacement Scaling Factor)
- **Maintenance Note**: *2025-03-26 S07: Old anemometer cups cracked. Fitted the new anemometer from the spares box (different brand, plugs into the same port). Spinning fine.*
- **Wind Speed Ratio**:
  - Before 2025-03-26: Mean wind speed was \(10.89 \text{ km/h}\), with an average ratio to S03 of \(1.10\).
  - After 2025-03-26: Mean wind speed dropped to \(2.51 \text{ km/h}\), with an average ratio to S03 of \(0.318\).
  - Scaling drop ratio: \(1.10 / 0.318 \approx 3.46 \approx 3.6\).
  - This matches the ratio between m/s and km/h (\(1 \text{ m/s} = 3.6 \text{ km/h}\)), indicating the replacement anemometer calibration pulses correspond to meters per second while the logger firmware assumed kilometers per hour.
- **Verdict**: Wind speed scaling fault (`correct` by scaling post-swap wind speeds by ~3.6 or `exclude`).

### S08 — Plains Grange Hall (SIM Outage & Duplicate Upload)
- **Maintenance Notes**:
  - *2025-03-17 S08: Data stopped showing up on the website since yesterday morning. Topped up the SIM data plan, came back in the evening.*
  - *2025-04-05 S08: Website showed the same day twice? Ignored, probably the website.*
- **Data Gaps & Duplicates**:
  - Transmission gap: 214 consecutive intervals (35.7 hours) missing between `2025-03-16 14:00 UTC` and `2025-03-18 01:30 UTC`.
  - Duplicate day: Exactly 144 duplicate intervals (24 hours) logged for `2025-04-05 00:00 UTC` to `2025-04-05 23:50 UTC` (identical measurements uploaded twice).
- **Verdict**: Missing interval (`exclude` / flag gap); duplicate upload (`exclude` duplicate records).

---

## 3. Comprehensive Anomaly & Action Matrix

| Station | Channel | Issue Type | Evidence | Proposed Action |
|---|---|---|---|---|
| **S06** | `metadata` | Clock rollback (-6h, MDT) | GPS NMEA jump on 2025-03-24 17:00 UTC; solar peak offset | `correct` (+6h to timestamps) |
| **S06** | `all` | Duplicate intervals (post-reboot) | 36 duplicate timestamps created by clock rollback | `correct` / deduplicate |
| **S05** | `metadata` | Coordinate mismatch | Installed lat 39.5700° vs GPS lat 39.7540° | `correct` metadata |
| **S05** | `rh_pct` | Sensor saturation (>100%, stuck) | RH up to 105%, continuous 100%+ for days during sunny period | `exclude` |
| **S03** | `temp_c` | Hardware reset/open circuit spikes | Single-interval values at -40.0°C and 85.0°C | `correct` (linear interp) |
| **S03** | `temp_c` | Frozen sensor flatline | Flatline at 6.5°C for 481 intervals (80.2h) | `exclude` |
| **S02** | `pressure_hpa` | Board swap calibration jump | +6.46 hPa baseline shift relative to peer stations after 2025-03-21 | `correct` (-6.46 hPa) or `exclude` |
| **S07** | `wind_kmh` | Anemometer scaling discrepancy | ~3.6x drop in wind speed magnitude relative to peers post-swap | `correct` (x3.6) or `exclude` |
| **S04** | `rain_mm` | Debris blockage (leaves/bird nest) | 0.0 mm recorded during regional 30-40 mm rain event | `exclude` |
| **S04** | `rain_mm` | Maintenance funnel flush | 33.4 mm recorded in 30 min on dry sunny day | `exclude` |
| **S08** | `all` | Telemetry transmission gap | 214 missing 10-minute intervals (SIM data expired) | `exclude` (gap flag) |
| **S08** | `all` | Duplicate server upload | 144 exact duplicate records for entire day of 2025-04-05 | `exclude` / deduplicate |
| **S01** | `all` | Extreme alpine weather | High altitude (2,913 m), -18.7°C, snow cover | `keep` |
