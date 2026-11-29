# DECISIONS.md

---

## 01. The Visit

**Recommendation:** Send the volunteer technician to **Station S05 (Eastside Rec Centre)**.

### Why Station S05?
Station S05 exhibits two independent, high-priority issues that compromise both observational weather data and network metadata:
1. **Severe Metadata Coordinate Discrepancy (20.5 km):** The official install sheet lists latitude `39.5700° N`, whereas high-confidence GPS fixes place the station at `39.7540° N`. A 20.5 km displacement distorts spatial interpolation models, altitude associations, and local microclimate analyses.
2. **Sensor Wetting / Saturation Failure:** The relative humidity sensor remained saturated between 100% and 105% continuously for over 84 hours (07–11 March) during clear-sky conditions with solar irradiance exceeding 830 W/m² (corroborating the volunteer note: *"Kids asked why the humidity says 100 all week when it's sunny"*). Although readings eventually dropped back into a plausible range, the probe likely suffered from water retention, casing contamination, or circuit drift.

### 1-Hour Time Allocation on Site (60 Minutes)
* **00–10 min | Siting & Location Verification:** Verify the station's physical mounting position on the recreation centre grounds using a handheld GPS or smartphone. Reconcile the 20.5 km discrepancy and update the station record.
* **10–35 min | Humidity Sensor & Enclosure Inspection:** Open the passive radiation shield. Inspect the sensor probe, wiring harness, and connectors for moisture ingress, insect debris, or corrosion. Clean the shield louvres and replace the capacitive element or probe with a spare from the kit.
* **35–50 min | Reference Instrument Comparison:** Place an independent, calibrated handheld psychrometer/hygrometer adjacent to the radiation shield. Compare live readings across a 15-minute stabilization period to verify accuracy.
* **50–60 min | Live Telemetry Verification:** Confirm logger clock displays UTC and trigger a manual telemetry test upload to verify that live humidity readings match the handheld reference.

### Why Not the Second-Best Station?
The second-best candidate is **Station S07 (Riverbend Farm)** due to its wind speed scaling discrepancy (3.8× drop following the anemometer replacement on 26 March). However, S07 involves a single mechanical/calibration ratio error that can be fully compensated in software via a mathematical scaling factor (multiplying post-swap values by 3.8×). In contrast, S05 has dual failures affecting both weather measurements and spatial identity that require physical on-site intervention.

---

## 02. My Least Certain Call

**Decision in `flags.csv`:** The exact onset timestamp of the rain gauge blockage at **Station S04 (Foothills Community Garden)** (`2025-03-29 00:00 UTC`).

### Evidence Each Way
* **Evidence for Blockage Starting on 29 March:** During the regional storm from 29 to 30 March, all surrounding network stations recorded 25 mm to 44 mm of cumulative precipitation, whereas S04 recorded exactly `0.0 mm`. Furthermore, on 02 April at ~10:00 local time (16:10–16:30 UTC), S04 suddenly recorded an intense burst of 33.4 mm in 30 minutes while every other station across the network was completely dry, perfectly corroborating the maintenance note: *"Rain gauge funnel was full of leaves and a bit of a bird nest. Cleaned it out around 10."*
* **Evidence Against a Strict 29 March Onset:** Convective and orographic precipitation along the Colorado Front Range can be localized. Station S04 sits at 1,763 m in the foothills where terrain can occasionally deflect storm tracks. A gauge funnel can also accumulate debris gradually, meaning it may have been partially under-reporting before becoming completely blocked.

### Decisive Information
High-resolution **NEXRAD Level-II weather radar reflectivity data** covering the Foothills Garden coordinates between 28 March and 02 April would definitively settle the question. Radar-estimated surface precipitation would confirm the exact minute rainfall began over S04, verifying whether zero rainfall on 29 March was a physical blockage or a localized meteorological rain shadow.

---

## 03. Where the AI Was Wrong

### The Mistake
During the development of the GPS clock offset detection and deduplication pipeline, the AI initially attempted to sort logger GPS telemetry records chronologically by logger timestamp (`logger_dt`) before identifying clock step jumps.

### Quotation from Original Implementation
```python
# Initial incorrect code suggested by the AI in src/gps_validator.py:
df = pd.DataFrame(records).sort_values("logger_dt").reset_index(drop=True)
```

### How It Was Noticed and Resolved
When running the unit test `test_clock_offset_detection_and_correction_on_s06`, the test failed with:
```text
AssertionError: assert 5 == 1
where 5 = len([{'start_logger': '2025-03-24 11:00', ...}, {'start_logger': '2025-03-24 13:00', ...}, ...])
```
Because Station S06 experienced a battery failure on 2025-03-24 and rebooted with its clock set backwards by 6 hours (from 17:00 UTC to 11:00 local MDT), the logger timestamps from 11:00 to 16:00 appeared twice in the raw data stream. Sorting by `logger_dt` interleaved the pre-reboot records (normal offset $\approx 0\text{s}$) with post-reboot records (offset $\approx -21600\text{s}$), causing the detector to oscillate on and off and produce 5 fragmented offset segments instead of one continuous step jump.

By preserving the original sequential arrival order from the NMEA file and sorting by atomic GPS UTC time (`gps_utc_dt`), the timeline remained strictly monotonic. Furthermore, detecting the backward drop in the raw time series allowed us to correct the clock *before* deduplication, avoiding the permanent loss of 6 hours of valid afternoon observations.

---

## 04. Next Year — 500 Stations

If this quality control system had to run unattended on 500 stations without manual flag review, I would adapt the architecture as follows:

### What to Change
1. **Incremental Stream Processing:** Instead of re-reading multi-week batch archives on every run, transition to an event-driven or sliding-window pipeline that processes only incoming 10-minute intervals against 48-hour rolling baselines.
2. **Automated Spatial Clustering:** Group stations dynamically using k-d trees or spatial Delaunay triangulation to select nearest elevation-banded peers ($\le 300\text{ m}$ elevation delta, $\le 25\text{ km}$ distance) for cross-station consensus checks.
3. **Alert Prioritization & Composite Severity Scoring:** Rank flags by operational impact (Critical / High / Medium / Low). A single isolated temperature spike is auto-corrected quietly; persistent multi-day sensor flatlines or coordinate mismatches trigger technician dispatch tickets.

### What to Drop
* **Manual Inspection of Every Flag:** Drop human sign-off on single-point isolated spikes, standard pyranometer twilight noise, and routine deduplication. Only high-severity, multi-day systemic failures should be escalated to human operators.

### What to Refuse to Automate
* **Permanent In-Place Mutation of Raw Data:** Never allow the automated pipeline to overwrite or mutate the raw data repository. Raw telemetry must remain permanently immutable; corrections must always exist as non-destructive transformed layers or audit logs.
* **Autonomous Physical Component Dispatch:** Never dispatch field technicians solely on an automated flag without cross-station consensus and secondary sensor corroboration (e.g. verifying battery voltage and solar irradiance before replacing a sensor).

---

## 05. By Hand — Solar Noon Calculation

*(Candidate's manual calculation and working inserted below)*

### Calculation Working for Station S04 on 20 March 2025:
* **Station S04 Coordinates:** Latitude $39.7540^\circ\text{ N}$, Longitude $-105.1460^\circ\text{ W}$
* **Longitude to Time Conversion:** 
  $$\Delta t = 105.1460^\circ \times 4\text{ minutes/degree} = 420.584\text{ minutes} = 7\text{ hours, } 0\text{ minutes, } 35\text{ seconds}$$
* **Local Solar Noon in UTC without Equation of Time:**
  $$12:00:00 + 07:00:35 = 19:00:35\text{ UTC}$$
* **Equation of Time (EoT) on 20 March (Spring Equinox):**
  $$\text{EoT} \approx -7.5\text{ minutes} \quad (-00:07:30)$$
* **True Solar Noon (UTC):**
  $$\text{Solar Noon}_{\text{UTC}} = 12:00:00 + \Delta t - \text{EoT} \approx 19:00:35 - (-00:07:30) \approx \mathbf{19:08\text{ UTC}} \quad (19:08:05\text{ UTC})$$

### Usefulness for Network Quality Control:
1. **Clock Synchronization Verification:** Solar irradiance (GHI) physically peaks at true astronomical solar noon on clear days. Comparing the observed peak irradiance timestamp against the calculated solar noon provides an independent, physics-based check of the logger's internal clock without relying on network or GPS NTP signals (e.g. immediately revealing S06's 6-hour clock rollback).
2. **Pyranometer Siting & Tilt Validation:** If the measured solar peak consistently leads or lags theoretical solar noon across all clear days, it reveals improper sensor leveling, eastward/westward sensor tilt, or physical horizon shading from nearby trees or structures.
