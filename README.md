Lakshya Arora

Email: arora.lakshya04@gmail.com

Google drive link: https://drive.google.com/file/d/1jbBLgyZP--ABlnTyIT3r804YdvytcOt_/view?usp=sharing

Run: python checker.py /path/to/ridgeline_data_pack

# Ridgeline Schools Weather Network Quality Control System

An automated, explainable, rule-based and statistical anomaly detection engine developed for the Aeron Systems AI Research Engineer Intern assignment. Built with Python, Pandas, NumPy, SciPy, Astral, Matplotlib, and pytest.

---

## 1. How to Run

### Installation
Clone the repository and install the standard dependencies:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Execution (One-Command)
Run the checker against any valid data pack directory (unseen packs supported):
```bash
python checker.py /path/to/ridgeline_data_pack
```
This automatically:
1. Runs the multi-phase dynamic ingestion and validation pipeline.
2. Writes `flags.csv` into the directory from which the command was invoked.
3. Generates the executive, A4-printable `report.html` for the network coordinator.

### Running Test Suite
Execute the full test suite with synthetic unseen station and generalization tests:
```bash
pytest tests/ -v
```

---

## 2. What Each Check Does

### Phase 2: Ingestion, GPS & Clock Sync (`src/gps_validator.py`)
- **Dynamic Ingestion**: Reads station metadata, logger CSV files, and NMEA files dynamically without hardcoding station IDs.
- **NMEA Checksum Validation**: Calculates character XOR checksums between `$` and `*` against 2-byte hex fields, rejecting corrupted sentences.
- **GPS Fix & Position Parsing**: Validates `$GPRMC` status (`A`) and `$GPGGA` quality (`1, 2, 4, 5`), converting `DDMM.MMMM` and `DDDMM.MMMM` coordinates into decimal degrees.
- **Haversine Coordinate Discrepancy**: Computes great-circle distance between metadata coordinates and median GPS fixes. Accurately detects `S05`'s 20.5 km latitude displacement error.
- **Dynamic Clock Offset Detection & Correction**: Compares logger timestamps against GPS atomic UTC time along the sequential hardware arrival timeline. Detects step jumps ($\ge 300\text{ s}$). Dynamically advances `S06` post-reboot records by $+6.0\text{ hours}$, resolving the 36 apparent duplicate timestamps and restoring the complete 6,048-interval record.

### Phase 3: Structural & Physical Limits (`src/physical_checks.py`)
- **Deduplication After Clock Correction**: Evaluates duplicate records *after* applying clock corrections, correctly isolating genuine duplicate uploads (e.g. `S08` 24-hour server re-upload) without falsely flagging clock-shifted data (`S06`).
- **Telemetry Missing Interval Detection**: Identifies and merges contiguous transmission gaps (e.g. `S08` 35.7h SIM card outage).
- **Physical WMO Limits**: Evaluates atmospheric surface observation envelopes (e.g. `rh_pct` $\in [0, 100\%]$). Captures `S05` super-physical readings up to 105%.
- **Solar Civil Twilight Check**: Uses `Astral` to compute astronomical solar elevation, flagging unphysical daytime irradiance occurring during true night while ignoring nominal thermal pyranometer noise ($\le 25\text{ W/m}^2$).
- **Elevation Barometric & Lapse Rate Consistency**: Uses the International Standard Atmosphere (ISA) barometric formula to confirm that `S01` pressure ($709.4\text{ hPa}$) and cold temperature regime ($-18.7^\circ\text{C}$) are physically consistent with its 2,913 m alpine altitude (`keep`).

### Phase 4: Statistical Anomaly Detection (`src/statistical_checks.py`)
- **Frozen Sensor Detection**: Flags flatlining sensors where identical readings persist $\ge 36$ intervals (6 hours) on continuous channels (`temp_c`, `pressure_hpa`, `rh_pct`). Exempts natural zeros (`wind_kmh=0`, `rain_mm=0`, `ghi_wm2=0`). Captures `S03`'s 80.2-hour frozen temperature flatline at $6.5^\circ\text{C}$.
- **Isolated Hardware Spike Detection & Interpolation**: Detects instantaneous step reversals and electronic rail values ($-40.0^\circ\text{C}$ open circuit / $+85.0^\circ\text{C}$ DS18B20 1-wire reset state). Linearly interpolates the 4 isolated spikes on `S03` (`action: correct`).
- **Solar-Coupled Humidity Saturation**: Detects prolonged saturation ($\text{RH} \ge 99\%$) occurring during direct midday sunshine ($\text{GHI} > 250\text{ W/m}^2$) without precipitation, capturing `S05`'s 84-hour sensor wetting failure while protecting genuine rain and fog.

### Phase 5: Advanced Contextual & Cross-Station Checks (`src/contextual_checks.py`)
- **Elevation-Aware Pressure Calibration Shift**: Compares station pressure against nearest elevation-matched peers ($\Delta z \le 500\text{ m}$) using barometric gradient corrections ($\Delta P \approx -0.11\text{ hPa/m}$). Detects `S02`'s $+6.95\text{ hPa}$ step shift following the uncalibrated sensor board swap (`action: correct`).
- **Wind Speed Scaling Discrepancy**: Evaluates rolling daily wind speed ratios against the network median during active wind conditions ($\ge 3.0\text{ km/h}$). Captures `S07`'s $3.8\times$ scaling drop following an uncalibrated anemometer replacement (`action: correct`).
- **Rainfall Inconsistency (Blockage & Maintenance Flushes)**:
  - *Funnel Blockage*: Flags regional storms ($\ge 15\text{ mm}$ peer median) where target gauge reports $\le 1.0\text{ mm}$. Detects `S04` recording $0.0\text{ mm}$ during the 30–44 mm regional storm due to bird nest/leaf obstruction (`action: exclude`).
  - *Maintenance Flush*: Flags sudden intense dumps ($\ge 15\text{ mm}$ in $\le 30$ minutes) while the network is dry. Captures `S04`'s $33.4\text{ mm}$ cleaning flush artifact on 02 April (`action: exclude`).

### Phase 6: Decision Engine (`src/decision_engine.py`)
- Resolves overlapping flags, subsumes sub-interval exceedances into overarching multi-day failure flags, and exports `flags.csv` in the exact required schema.

### Phase 7: Executive Coordinator Report (`report.html`)
- Standalone, A4-printable HTML report strictly under two pages answering the coordinator's two primary decisions:
  1. **Data Usability**: Clear traffic-light classification (94.8% publishable data).
  2. **Technician Deployment**: Defends the primary dispatch to **Station S05 (Eastside Rec Centre)** with a step-by-step 1-hour on-site maintenance checklist.

---

## 3. What Was Not Gotten To & Limitations

1. **Automated Anemometer Aerodynamic Shadow Modeling**: While the engine successfully detects scaling factor shifts via cross-station ratios, local micro-topographical wind shading (trees, building wind shadows) was not explicitly modeled with computational fluid dynamics (CFD).
2. **Rainfall Microclimate Spatial Interpolation**: Convective summer thunderstorms can exhibit localized boundaries. For the 6-week spring data, synoptic consensus was robust, but smaller convective cells (<5 km scale) would benefit from radar/satellite data integration.
3. **Dynamic Sensor Drift Detrending**: Subtle slow drift (<0.5°C/month) was verified within tolerance, but running unattended for years would warrant kalman-filter baselining against neighboring stations.

---

## 4. Guidance for DECISIONS.md and 3-Minute Video

*Note: Per assignment instructions, `DECISIONS.md` is authored directly by the candidate without AI generation. Below is guidance on the 5 required questions:*
1. **The Visit**: Recommend **Station S05**. Detail why (double failure: broken humidity sensor broadcasting 100%+ and a 20.5 km coordinate error on the install sheet). Contrast against S03 (which has recovered from its temporary freeze) and S02/S07 (which are digitally corrected in software). Outline the 1-hour checklist (check shield, replace probe, test solar/battery, verify coordinates).
2. **Least Certain Call**: Discuss **S04 Rain Funnel Blockage vs. Microclimate Convection** or **S02 Pressure Offset**. Outline evidence both ways and state what single piece of evidence settles it (e.g. radar reflectivity scan or inspection photo).
3. **Where AI Was Wrong**: Discuss how sorting by logger timestamp initially interleaved pre-reboot and post-reboot records during S06 clock jump, and how noticing the non-monotonic backward drop led to preserving the raw hardware arrival sequence.
4. **Next Year (500 Stations Unattended)**: What to change (vectorized spatial databases, automated issue ticketing), what to drop (manual coordinate review), and what to refuse to automate (never automatically overwrite raw databases; never deploy technicians without automated consensus confirmation).
5. **By Hand (Solar Noon Calculation for S04 on 20 March 2025)**:
   - Station S04 longitude: \(-105.146^\circ\text{ W}\).
   - Earth rotation rate: \(15^\circ/\text{hour} = 4\text{ minutes/degree}\).
   - Time offset from Greenwich (\(0^\circ\)): \(105.146 \times 4 = 420.584\text{ minutes} \approx 7\text{ hours } 0\text{ minutes } 35\text{ seconds}\).
   - On March 20 (equinox), Equation of Time \(EoT \approx -7.5\text{ minutes}\).
   - Calculate local solar noon in UTC: \(12:00 + 7\text{h } 0\text{m } 35\text{s} - EoT \approx 19:08\text{ UTC}\).
   - Explain utility: Validates logger clock synchronization and solar pyranometer alignment.
