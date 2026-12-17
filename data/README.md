# Data — WaitWise AI

This directory holds the GTFS transit feed that powers journey planning, ETA enrichment and stop search in the WaitWise AI backend.

---

## Directory layout

```
data/
  raw/
    Version1/      ← Place all GTFS files here (see below)
  processed/       ← Generated outputs; excluded from Git
```

`data/raw/` is excluded from Git (see `.gitignore`). You must obtain and place the files manually before the backend will respond to journey or stop requests.

---

## GTFS Feed

### Feed metadata (from `feed_info.txt`)

| Field | Value |
|---|---|
| Feed version | `v32` |
| Feed language | `en` |
| Feed validity | 2025-01-01 → 2040-01-01 |
| Publisher 1 | Delhi Transport Corporation |
| Publisher 1 URL | http://dtc.delhi.gov.in/ |
| Publisher 2 | Delhi Integrated Multi-Modal Transit System Ltd. (DIMTS) |
| Publisher 2 URL | https://www.dimts.in/ |

The feed covers Delhi DTC and DIMTS bus routes. Timezone: `Asia/Kolkata`.

---

## Required files

The backend will not start journey or stop searches without all five of these files present under `data/raw/Version1/`:

| File | Used by | Purpose |
|---|---|---|
| `stops.txt` | `stop_service.py`, `journey_service.py`, `transfer_planner.py` | Stop IDs, names and WGS-84 coordinates |
| `stop_times.txt` | `journey_planner.py`, `transfer_planner.py` | Scheduled arrival and departure times for every trip at every stop |
| `trips.txt` | `journey_planner.py`, `transfer_planner.py` | Trip definitions linking routes to service calendars |
| `routes.txt` | `journey_service.py`, `transfer_planner.py` | Route names displayed in journey results |
| `calendar.txt` | `journey_service.py`, `journey_planner.py`, `gtfs_explorer.py` | Service day patterns (which days each service runs) |

---

## Optional files

These files are present in the v32 feed but are not imported by any backend module. They are safe to include and may be used by future components.

| File | Purpose |
|---|---|
| `shapes.txt` | Polyline coordinates for each trip's route path — useful for map rendering |
| `agency.txt` | Agency name, URL, timezone and contact details |
| `feed_info.txt` | Feed publisher, version and validity dates |

---

## Download source and licence

> ⚠️ **Requires verification before this repository is made public.**

The feed metadata records the publisher URLs as:
- DTC: http://dtc.delhi.gov.in/
- DIMTS: https://www.dimts.in/

**A verified, stable download URL and the specific licence terms governing redistribution have not been confirmed from project materials.** Delhi GTFS data has historically been distributed through India's Open Government Data platform ([data.gov.in](https://data.gov.in)) and through the Unified OpenTransit Data (UOTD) initiative, but the exact source URL for feed version v32 must be located and recorded before this repository is shared publicly.

**Do not redistribute this data** in a public repository until you have:
1. Located the original download page for feed version v32.
2. Confirmed the licence allows redistribution (e.g. NLOD, CC-BY, ODbL or equivalent).
3. Added the confirmed URL and licence terms to this file.

---

## Setup instructions

1. Obtain the Delhi GTFS feed (v32 or later) from the publisher.
2. Extract the archive.
3. Copy the extracted `.txt` files into `data/raw/Version1/`:

```
data/
  raw/
    Version1/
      stops.txt
      stop_times.txt
      trips.txt
      routes.txt
      calendar.txt
      shapes.txt        ← optional
      agency.txt        ← optional
      feed_info.txt     ← optional
```

4. Verify the files are present:

```bash
# From project root
ls data/raw/Version1/
```

5. Start the backend — it will load `stops.txt` on the first stop-search request and the full GTFS files on the first journey search:

```bash
cd backend
uvicorn main:app --reload
```

If any required file is missing, the relevant endpoint will return HTTP 503 with a message identifying the missing file.

---

## Notes on file sizes

`stop_times.txt` for a city-wide Delhi feed can be large (potentially tens of megabytes). GitHub's standard file-size limit is 50 MB; files over 100 MB require Git LFS. This is one reason `data/raw/` is excluded from version control.
