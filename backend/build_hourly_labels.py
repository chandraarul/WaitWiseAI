"""
build_hourly_labels.py
======================
Produces data/processed/noaa_hourly_labels.csv from local NOAA ISD files.

Source:  data/raw/noaa/421810-99999-{2024,2025}.gz
Output:  data/processed/noaa_hourly_labels.csv

Columns
-------
timestamp_utc : YYYY-MM-DDTHH:00  (UTC, one row per unique UTC hour)
fog_label     : 1 = fog, 0 = non-fog, blank = discarded

OR rule (agreed in prior session)
-----------------------------------
- FOG      : ≥1 observation in the hour carries a MW or AW present-weather
              code 40–49 with quality flag 0, 1, or 5.
- NON-FOG  : No fog code present, but ≥1 observation has any valid
              weather code (quality 0/1/5).
- DISCARD  : Every observation in the hour either has no MW/AW field or
             has only bad-quality codes (quality 2, 3, or 9).

Validation targets (from local analysis on the same files)
-----------------------------------------------------------
Nov 2024 : fog=25   non-fog=594  discard=0   unique=619
Dec 2024 : fog=20   non-fog=693  discard=0   unique=713
Jan 2025 : fog=124  non-fog=613  discard=0   unique=737
Feb 2025 : fog=17   non-fog=634  discard=6   unique=657
Season   : fog=186  non-fog=2534 discard=6   unique=2726
"""

import csv
import gzip
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT      = Path(__file__).resolve().parent.parent
NOAA_DIR  = ROOT / "data" / "raw"  / "noaa"
OUT_DIR   = ROOT / "data" / "processed"
OUT_CSV   = OUT_DIR / "noaa_hourly_labels.csv"

OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
GOOD_QC    = {"0", "1", "5"}
STRICT_FOG = set(range(40, 50))
MONTHS     = {"202411", "202412", "202501", "202502"}

EXPECTED = {
    "202411": {"fog": 25,  "nonfog": 594, "discard": 0,  "unique": 619},
    "202412": {"fog": 20,  "nonfog": 693, "discard": 0,  "unique": 713},
    "202501": {"fog": 124, "nonfog": 613, "discard": 0,  "unique": 737},
    "202502": {"fog": 17,  "nonfog": 634, "discard": 6,  "unique": 657},
}

# ---------------------------------------------------------------------------
# Parse MW/AW additional-data section
# ---------------------------------------------------------------------------
def parse_weather(addl: str) -> list[tuple[int, str]]:
    hits, pos = [], 0
    while pos <= len(addl) - 6:
        tag = addl[pos:pos+3]
        if len(tag) == 3 and tag[:2] in ("MW", "AW") and tag[2].isdigit():
            try:
                code = int(addl[pos+3:pos+5])
                qual = addl[pos+5:pos+6]
                hits.append((code, qual))
                pos += 6
                continue
            except ValueError:
                pass
        pos += 1
    return hits


# ---------------------------------------------------------------------------
# Pass 1 — collect per-hour signal flags
# ---------------------------------------------------------------------------
# hour_key = "YYYYMMDD HH"
hour_fog    : dict[str, bool] = defaultdict(bool)
hour_nonfog : dict[str, bool] = defaultdict(bool)
hour_seen   : set[str]        = set()

for year in (2024, 2025):
    gz = NOAA_DIR / f"421810-99999-{year}.gz"
    if not gz.exists():
        raise FileNotFoundError(f"Required file missing: {gz}")
    with gzip.open(gz, "rt", encoding="latin-1") as fh:
        for line in fh:
            if len(line) < 25:
                continue
            if line[15:21] not in MONTHS:
                continue
            hk = line[15:23] + " " + line[23:25]
            hour_seen.add(hk)
            obs = parse_weather(line[105:])
            if not obs:
                continue
            good = {c for c, q in obs if q in GOOD_QC}
            if not good:
                continue
            if good & STRICT_FOG:
                hour_fog[hk] = True
            else:
                hour_nonfog[hk] = True

# ---------------------------------------------------------------------------
# Classify and sort
# ---------------------------------------------------------------------------
rows = []
for hk in sorted(hour_seen):
    # ISO-8601 timestamp from YYYYMMDD HH
    ts = f"{hk[:4]}-{hk[4:6]}-{hk[6:8]}T{hk[9:11]}:00"
    if hour_fog[hk]:
        label = "1"
    elif hour_nonfog[hk]:
        label = "0"
    else:
        label = ""   # discard
    rows.append((ts, label, hk[:6]))   # carry month for validation

# ---------------------------------------------------------------------------
# Write CSV
# ---------------------------------------------------------------------------
with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
    writer = csv.writer(fh)
    writer.writerow(["timestamp_utc", "fog_label"])
    for ts, label, _ in rows:
        writer.writerow([ts, label])

print(f"Written: {OUT_CSV}  ({len(rows)} rows)")

# ---------------------------------------------------------------------------
# Validate monthly counts
# ---------------------------------------------------------------------------
from collections import Counter
month_counts: dict[str, Counter] = defaultdict(Counter)
for _, label, mon in rows:
    if label == "1":
        month_counts[mon]["fog"] += 1
    elif label == "0":
        month_counts[mon]["nonfog"] += 1
    else:
        month_counts[mon]["discard"] += 1

print(f"\n{'Month':<10} {'Unique':>8} {'Fog':>6} {'Non-fog':>9} {'Discard':>9}  {'Match'}")
print("-" * 58)
all_ok = True
for mon in sorted(EXPECTED):
    exp  = EXPECTED[mon]
    got  = month_counts[mon]
    u    = got["fog"] + got["nonfog"] + got["discard"]
    ok   = (got["fog"]   == exp["fog"]   and
            got["nonfog"] == exp["nonfog"] and
            got["discard"] == exp["discard"] and
            u == exp["unique"])
    flag = "OK" if ok else "MISMATCH"
    if not ok:
        all_ok = False
    print(f"{mon:<10} {u:>8} {got['fog']:>6} {got['nonfog']:>9} {got['discard']:>9}  {flag}")

print("-" * 58)
fog_t = sum(month_counts[m]["fog"]     for m in EXPECTED)
non_t = sum(month_counts[m]["nonfog"]  for m in EXPECTED)
dis_t = sum(month_counts[m]["discard"] for m in EXPECTED)
tot   = fog_t + non_t + dis_t
print(f"{'SEASON':<10} {tot:>8} {fog_t:>6} {non_t:>9} {dis_t:>9}  {'OK' if all_ok else 'MISMATCH'}")
print(f"\nFog rate: {100*fog_t/max(tot,1):.1f}%")
print(f"\nValidation {'PASSED' if all_ok else 'FAILED'}.")
