"""
build_hourly_features.py
========================
Extracts hourly weather features from NOAA ISD raw station files and
aligns them with the fog labels produced by build_hourly_labels.py.

Source files
------------
  data/raw/noaa/421810-99999-{2024,2025}.gz   NOAA ISD fixed-width

Output file
-----------
  data/processed/noaa_hourly_features.csv

Design decisions
----------------
* Only quality-validated mandatory-block fields are used.  Quality
  flags 0, 1, and 5 are accepted ("passed", "suspect but used",
  "not formally checked").  Quality 2, 3, and 9 are rejected.
* Five raw variables are extracted: air temperature, dew-point
  temperature, visibility, wind speed, and relative humidity
  (derived from temperature and dew point using the Magnus formula).
  Sea-level pressure is omitted: it is absent (99999) in all FM-15
  records, which make up the majority of observations.
* Hourly aggregation uses the mean of accepted observations within
  each UTC hour.  Hours with zero accepted values for a variable
  produce NaN for that variable.
* NO-LEAKAGE RULE: features for label hour H are built from
  observations whose timestamp falls in the PRECEDING hour
  [H-1 00:00, H-1 59:59] UTC — i.e. everything the model would
  have known before hour H begins.  This is enforced by aligning
  feature_hour = obs_hour + 1h before the join.

ISD mandatory-block field positions (0-based, Python slices)
------------------------------------------------------------
  [15:19]  year
  [19:21]  month
  [21:23]  day
  [23:25]  hour
  [25:27]  minute (not used for grouping)
  [65:69]  wind speed    m/s × 10;  missing = 9999
  [69]     wind speed quality flag
  [78:84]  visibility    metres;    missing = 999999
  [84]     visibility quality flag
  [87:92]  air temp      °C × 10;   missing = +9999
  [92]     air temp quality flag
  [93:98]  dew point     °C × 10;   missing = +9999
  [98]     dew point quality flag

Relative humidity derivation (Magnus formula)
---------------------------------------------
  γ(T) = (a·T)/(b+T)
  RH   = 100 × exp(γ(Td) − γ(T))
  a = 17.625,  b = 243.04  (August-Roche-Magnus coefficients)
"""

import csv
import gzip
import math
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT     = Path(__file__).resolve().parent.parent
NOAA_DIR = ROOT / "data" / "raw" / "noaa"
OUT_DIR  = ROOT / "data" / "processed"
LABELS   = OUT_DIR / "noaa_hourly_labels.csv"
OUT_CSV  = OUT_DIR / "noaa_hourly_features.csv"

OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
GOOD_QC = {"0", "1", "5"}
MONTHS  = {"202411", "202412", "202501", "202502"}

# Magnus formula coefficients (Alduchov & Eskridge 1996)
_A = 17.625
_B = 243.04


def _rh(temp_c: float, dew_c: float) -> float:
    """Return relative humidity (%) from temperature and dew point (°C)."""
    gamma_t  = (_A * temp_c) / (_B + temp_c)
    gamma_td = (_A * dew_c)  / (_B + dew_c)
    return 100.0 * math.exp(gamma_td - gamma_t)


# ---------------------------------------------------------------------------
# Pass 1 — collect per-observation values keyed by UTC hour
# ---------------------------------------------------------------------------
# Key: "YYYYMMDD HH"  (the observation's own hour)
# Value: lists of accepted float values for each variable

HourKey = str

temps : dict[HourKey, list[float]] = defaultdict(list)
dews  : dict[HourKey, list[float]] = defaultdict(list)
viss  : dict[HourKey, list[float]] = defaultdict(list)
winds : dict[HourKey, list[float]] = defaultdict(list)
rhs   : dict[HourKey, list[float]] = defaultdict(list)   # derived

obs_hours: set[HourKey] = set()

for year in (2024, 2025):
    gz = NOAA_DIR / f"421810-99999-{year}.gz"
    if not gz.exists():
        raise FileNotFoundError(f"Required file missing: {gz}")

    with gzip.open(gz, "rt", encoding="latin-1") as fh:
        for line in fh:
            if len(line) < 105:
                continue
            # Filter to target months only
            month_key = line[15:21]   # YYYYMM
            if month_key not in MONTHS:
                continue

            hk = line[15:23] + " " + line[23:25]   # "YYYYMMDD HH"
            obs_hours.add(hk)

            # --- Wind speed ---
            ws_raw  = line[65:69]
            ws_qual = line[69:70]
            if ws_qual in GOOD_QC and ws_raw != "9999":
                try:
                    winds[hk].append(int(ws_raw) / 10.0)   # → m/s
                except ValueError:
                    pass

            # --- Visibility ---
            vis_raw  = line[78:84]
            vis_qual = line[84:85]
            if vis_qual in GOOD_QC and vis_raw != "999999":
                try:
                    viss[hk].append(float(vis_raw))         # metres
                except ValueError:
                    pass

            # --- Air temperature ---
            tmp_raw  = line[87:92]
            tmp_qual = line[92:93]
            t_ok = False
            if tmp_qual in GOOD_QC and tmp_raw not in ("+9999", "-9999", "99999"):
                try:
                    t_c = int(tmp_raw) / 10.0               # → °C
                    temps[hk].append(t_c)
                    t_ok = True
                except ValueError:
                    pass

            # --- Dew point ---
            dew_raw  = line[93:98]
            dew_qual = line[98:99]
            d_ok = False
            if dew_qual in GOOD_QC and dew_raw not in ("+9999", "-9999", "99999"):
                try:
                    d_c = int(dew_raw) / 10.0               # → °C
                    dews[hk].append(d_c)
                    d_ok = True
                except ValueError:
                    pass

            # --- Derived RH (only when both T and Td passed QC) ---
            if t_ok and d_ok:
                try:
                    rhs[hk].append(_rh(t_c, d_c))
                except (ZeroDivisionError, ValueError):
                    pass

# ---------------------------------------------------------------------------
# Pass 2 — aggregate to hourly means
# ---------------------------------------------------------------------------

def _mean(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 3) if vals else None


hourly: dict[HourKey, dict] = {}
for hk in obs_hours:
    hourly[hk] = {
        "temp_c":      _mean(temps[hk]),
        "dew_c":       _mean(dews[hk]),
        "rh_pct":      _mean(rhs[hk]),
        "vis_m":       _mean(viss[hk]),
        "wind_ms":     _mean(winds[hk]),
    }

# ---------------------------------------------------------------------------
# Pass 3 — apply no-leakage shift: feature hour = obs hour + 1
#
# The ISD observation for hour H captures conditions during hour H.
# To predict fog at hour H+1 (the label hour), we associate those
# observations with label_hour H+1.  This ensures the model only sees
# data available before the target hour begins.
# ---------------------------------------------------------------------------
from datetime import datetime, timedelta

def _hk_to_dt(hk: HourKey) -> datetime:
    """'YYYYMMDD HH' → naive datetime."""
    return datetime.strptime(hk, "%Y%m%d %H")

def _dt_to_label_key(dt: datetime) -> str:
    """datetime → ISO label key 'YYYY-MM-DDTHH:00'."""
    return dt.strftime("%Y-%m-%dT%H:00")

# Map label_key → feature dict (shifted forward by 1 hour)
shifted: dict[str, dict] = {}
for hk, feat in hourly.items():
    dt_obs   = _hk_to_dt(hk)
    dt_label = dt_obs + timedelta(hours=1)
    lk = _dt_to_label_key(dt_label)
    # Only keep hours within our label months (avoid spill-over)
    if dt_label.strftime("%Y%m") in MONTHS:
        shifted[lk] = feat

# ---------------------------------------------------------------------------
# Pass 4 — load labels and join
# ---------------------------------------------------------------------------

rows: list[dict] = []
missing_feature_hours = 0

with open(LABELS, newline="", encoding="utf-8") as fh:
    reader = csv.DictReader(fh)
    for row in reader:
        label_key = row["timestamp_utc"]   # already "YYYY-MM-DDTHH:00"
        fog_label = row["fog_label"]

        feat = shifted.get(label_key, {})
        rows.append({
            "timestamp_utc": label_key,
            "fog_label":     fog_label,
            "temp_c":        feat.get("temp_c"),
            "dew_c":         feat.get("dew_c"),
            "rh_pct":        feat.get("rh_pct"),
            "vis_m":         feat.get("vis_m"),
            "wind_ms":       feat.get("wind_ms"),
        })
        if not feat:
            missing_feature_hours += 1

# ---------------------------------------------------------------------------
# Write CSV
# ---------------------------------------------------------------------------

COLUMNS = ["timestamp_utc", "fog_label", "temp_c", "dew_c", "rh_pct",
           "vis_m", "wind_ms"]

with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=COLUMNS)
    writer.writeheader()
    for r in rows:
        writer.writerow(r)

print(f"Written: {OUT_CSV}  ({len(rows)} rows)")

# ---------------------------------------------------------------------------
# Summary statistics
# ---------------------------------------------------------------------------

total = len(rows)
print(f"\nTotal rows            : {total}")
print(f"Hours with no features: {missing_feature_hours}")

for col in ["temp_c", "dew_c", "rh_pct", "vis_m", "wind_ms"]:
    vals = [r[col] for r in rows if r[col] is not None]
    missing = total - len(vals)
    if vals:
        print(
            f"{col:<12}: n={len(vals):>5}  missing={missing:>4}  "
            f"min={min(vals):>8.2f}  max={max(vals):>8.2f}  "
            f"mean={sum(vals)/len(vals):>7.2f}"
        )
    else:
        print(f"{col:<12}: all missing")

# Count per fog-label class (excluding discarded blanks)
fog_rows   = [r for r in rows if r["fog_label"] == "1"]
nonfog_rows= [r for r in rows if r["fog_label"] == "0"]
discard    = [r for r in rows if r["fog_label"] == ""]
print(f"\nFog rows    : {len(fog_rows)}")
print(f"Non-fog rows: {len(nonfog_rows)}")
print(f"Discarded   : {len(discard)}")
print("\nDone.")
