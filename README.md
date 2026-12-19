# WaitWise AI — Intelligent Winter Commute Companion

WaitWise AI helps Delhi-NCR commuters make a faster, better-informed decision during winter disruptions: **stay and wait** for the current bus, or **switch** to a better alternative. The system is a fully-tested FastAPI backend paired with a React/Vite frontend, powered by the Delhi GTFS schedule, real-time weather data and community-sourced disruption reports.

---

## The Problem

Delhi winters bring dense fog, smog and poor visibility that disrupt bus services without warning. A commuter standing at a stop at 7 am in near-zero visibility faces a genuinely difficult question: has the bus been delayed, should I wait longer, or is there an earlier alternative I should take instead? Getting that decision wrong means either missing a faster bus or abandoning a bus that is about to arrive.

WaitWise AI addresses that decision point with a transparent, rule-based recommendation engine that integrates scheduled journey data, real-time weather risk and community observations — while being explicit about what it cannot know.

---

## WAIT vs SWITCH

The core output of the system is a single, explained recommendation for a chosen journey:

| Action | Meaning |
|---|---|
| **WAIT** | No feasible alternative arrives meaningfully earlier. Stay with the selected bus. |
| **SWITCH** | A viable alternative arrives at least 10 minutes earlier and is still boardable. |
| **INSUFFICIENT_DATA** | The situation is ambiguous — the scheduled departure has passed with no live tracking data available, the journey is already completed, or no valid journey data exists. |

Weather and community reports provide **context** alongside the recommendation. They do not change the WAIT/SWITCH outcome — only scheduled arrival times and feasibility drive the action.

---

## Implemented Backend Capabilities

| Capability | Implementation |
|---|---|
| Direct and one-transfer journey search | `journey_service.py`, `journey_planner.py`, `transfer_planner.py` |
| Scheduled ETA enrichment (countdown, feasibility, status) | `eta_service.py` |
| WAIT / SWITCH / INSUFFICIENT_DATA decision engine | `decision_engine.py` |
| Multi-criterion alternative ranking (arrival saving, departure wait, transfer penalty, weather-risk discount) | `decision_engine.py` — `_score_alternative()`, `_find_best_alternative()` |
| Real-time Delhi weather and environmental risk classification | `weather_service.py` → Open-Meteo API |
| Anonymous community disruption report submission and retrieval | `community_service.py` |
| Heuristic TrustScore for community reports (0–100) | `trust_score.py` |
| GTFS stop search by name | `stop_service.search_stops()` |
| Nearby-stop lookup by GPS coordinate (Haversine) | `stop_service.get_stops_nearby()` |
| CORS middleware with configurable allowed origins | `main.py` |
| React/Vite single-page application for commuters | `frontend/src/` — 5 components, responsive styling implemented (manual browser verification pending) |
| Full pytest suite — 607 tests, 17 subtests, zero failures | `backend/test_*.py` |

---

## Architecture

```
frontend/                  ← React/Vite SPA (implemented)
  src/
    App.tsx                ← Root component: Plan → Pick → Decide flow
    styles.css             ← Dark-theme stylesheet, responsive styling implemented (manual browser verification pending)
    api/client.ts          ← Typed fetch wrappers for all backend endpoints
    api/types.ts           ← TypeScript interfaces mirroring backend schemas
    components/
      StopSearchField.tsx  ← Debounced name search + GPS nearby lookup
      JourneyList.tsx      ← Journey cards with scheduled times and Decide CTA
      DecisionCard.tsx     ← WAIT/SWITCH verdict, journey comparison, weather, reports
      CommunityReports.tsx ← Report submission form and active-report list
      TrustScoreDetails.tsx← Lazily-fetched per-report TrustScore breakdown
backend/
  main.py              ← FastAPI app: CORS, all endpoints
  journey_service.py   ← Combines direct + transfer journey search
  journey_planner.py   ← Direct GTFS journey search
  transfer_planner.py  ← One-transfer GTFS journey search
  eta_service.py       ← Scheduled countdown enrichment
  decision_engine.py   ← WAIT / SWITCH decision rules + multi-criterion ranking
  weather_service.py   ← Open-Meteo weather + risk classification
  community_service.py ← Report storage and retrieval (local JSON)
  trust_score.py       ← Heuristic reliability score for reports
  stop_service.py      ← Stop search and proximity lookup
  gtfs_explorer.py     ← Development/exploration utilities
  validate_gtfs.py     ← One-off GTFS validation script
data/
  raw/Version1/        ← GTFS feed files (see data/README.md)
  processed/           ← Excluded from Git
```

---

## API Endpoints

All endpoints are documented interactively at `http://localhost:8000/docs` (Swagger UI) and `http://localhost:8000/redoc` once the server is running.

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service health check. Returns version and a data-note. |
| `POST` | `/journeys/search` | Search direct and one-transfer journeys between two stop IDs. Each result is enriched with scheduled ETA countdowns. |
| `POST` | `/decision/evaluate` | Evaluate WAIT or SWITCH for a chosen journey index. Returns the action, reasons, weather context and active community reports for the origin stop. |
| `GET` | `/stops/search` | Case-insensitive partial search over Delhi GTFS stop names. Params: `q` (required), `limit` (1–200, default 10). |
| `GET` | `/stops/nearby` | Find stops within a radius of a GPS coordinate, ordered by distance. Params: `latitude`, `longitude` (required); `radius_km` (default 2.0, max 50); `limit` (default 10, max 200). |
| `POST` | `/reports` | Submit an anonymous community disruption report. Categories: `BUS_MISSING`, `STOP_SKIPPED`, `CROWDING`, `ROUTE_DISRUPTION`, `POOR_VISIBILITY`. Reports expire after 90 minutes by default; the caller may request up to 480 minutes (8 hours). Returns HTTP 201. |
| `GET` | `/reports` | Retrieve non-expired community reports. Optional filters: `route_id`, `stop_id`. Results are newest-first. |
| `GET` | `/reports/{report_id}/trust-score` | Calculate the heuristic TrustScore (0–100) for a specific report, using its freshness, completeness and corroboration by other active reports. |

### Decision engine thresholds (defaults, all configurable per request)

| Parameter | Default | Meaning |
|---|---|---|
| `min_improvement_mins` | 10 min | Minimum arrival saving required before a SWITCH is recommended. |
| `max_wait_mins` | 30 min | If the selected bus departs more than this far away, an earlier alternative is worth considering. |
| `departed_uncertainty_mins` | 20 min | If the scheduled departure passed more than this long ago, the engine cannot determine whether the bus ran — returns INSUFFICIENT_DATA. |

---

## Setup

### Requirements

- Python **3.14.2** (the version on which the test suite passes; any Python ≥ 3.10 with `zoneinfo` and `match` support should work — verify before use)
- Node.js **≥ 18** and npm (for the frontend)
- The Delhi GTFS dataset placed at `data/raw/Version1/` (see [data/README.md](data/README.md))

### Create and activate a virtual environment

```bash
# Windows
python -m venv backend/.venv
backend\.venv\Scripts\activate

# macOS / Linux
python3 -m venv backend/.venv
source backend/.venv/bin/activate
```

### Install dependencies

```bash
pip install -r backend/requirements.txt
```

Installed packages:

| Package | Minimum version | Purpose |
|---|---|---|
| `fastapi[standard]` | ≥ 0.100 | Web framework and OpenAPI documentation |
| `uvicorn[standard]` | ≥ 0.23 | ASGI server |
| `pandas` | ≥ 2.0 | GTFS data loading and journey search |
| `numpy` | ≥ 1.24 | Numerical support for pandas |

No other packages are required. The weather service uses Python's built-in `urllib`. Haversine distance uses `math`.

### Install frontend dependencies

```bash
cd frontend
npm install
```

---

## GTFS Dataset Setup

See [data/README.md](data/README.md) for full instructions. The GTFS feed must be placed at:

```
data/raw/Version1/
  stops.txt
  stop_times.txt
  trips.txt
  routes.txt
  calendar.txt
```

The `data/raw/` directory is excluded from Git. The backend will return HTTP 503 on any journey or stop endpoint if the files are absent.

---

## Starting the Backend

```bash
# From the project root (D:\Desktop\W\WaitWiseAI)
cd backend
uvicorn main:app --reload
```

The server starts at `http://localhost:8000`. Swagger UI: `http://localhost:8000/docs`.

For production, omit `--reload` and bind to a specific host and port:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

---

## Starting the Frontend

```bash
cd frontend
npm run dev
```

The dev server starts at `http://localhost:5173`. The backend must be running at `http://localhost:8000` for all API calls to succeed.

To build for production:

```bash
npm run build
# Output is in frontend/dist/
```

---

## Running the Tests

```bash
# From backend/
cd backend
python -m pytest . --tb=short -q
```

Expected result: **607 passed, 17 subtests passed** (551 existing tests + 56 new tests covering `journey_planner.py` and the multi-criterion ranking engine). The suite includes unit tests for all services and API integration tests for all endpoints.

To run a single test file:

```bash
python -m pytest test_api_decision.py -v
```

---

## CORS Configuration

The backend accepts cross-origin requests from allowed origins only. The default origin for local development is `http://localhost:5173` (the standard Vite dev server port). Set the `CORS_ALLOWED_ORIGINS` environment variable before starting the server to override this.

```bash
# Single origin (Windows)
set CORS_ALLOWED_ORIGINS=https://waitwise.example.com
uvicorn main:app

# Multiple comma-separated origins (Linux / macOS / Docker)
CORS_ALLOWED_ORIGINS=https://waitwise.example.com,https://admin.waitwise.example.com uvicorn main:app
```

`allow_credentials` is `False`. The API is stateless and anonymous — no cookies or `Authorization` headers are used.

---

## Current Limitations

These are deliberate design constraints, not oversights. They are stated explicitly in every API response via `data_note` and `data_limitations` fields.

**Static schedule data only.**
All journey times come from the Delhi GTFS timetable (feed version v32). The backend does not connect to any live vehicle-tracking feed. Scheduled departure and arrival times are estimates; they do not reflect actual bus positions or real-world delays.

**No live bus tracking.**
The system cannot determine whether a bus that has already departed its scheduled stop is running on time, running late or was cancelled. When this ambiguity arises, the decision engine returns `INSUFFICIENT_DATA` rather than guessing.

**Weather is a risk signal, not proof of delay.**
The weather service classifies environmental conditions as `low`, `moderate` or `high` risk. A `high` risk rating means conditions are adverse; it does not confirm that a specific bus is delayed. Weather context appears in the decision response as explanatory information and does not change the WAIT/SWITCH action.

**Community reports are unverified observations.**
Any commuter can submit a report anonymously. A single report does not confirm a service disruption. Multiple reports for the same route/stop increase TrustScore but do not prove a disruption because multiple reports may originate from the same person. Reports are stored in `backend/community_reports.json`, which is created automatically on the first submission and excluded from Git.

**TrustScore is a heuristic, not a calibrated probability.**
TrustScore (0–100) reflects report freshness, location completeness and corroboration count. It is not a statistically trained model and does not produce a probability that a disruption has occurred. A score of 80 does not mean there is an 80% chance the bus is missing.

**Community reports do not influence the WAIT/SWITCH decision calculation.**
Active reports at the origin stop are retrieved and included in the decision response as contextual information. The WAIT/SWITCH recommendation itself is computed solely from scheduled journey timing. This is an intentional current-state limitation — connecting report signals to the decision logic is planned.

**Multi-criterion ranking is a heuristic, not a trained model.**
The alternative-ranking engine scores candidates by arrival improvement, departure-wait penalty, transfer complexity and weather-risk discount. The weights are hand-tuned constants, not learned from historical outcome data. The ranking selects the best available alternative; it does not predict which bus will actually arrive first.

---

## Planned Components

The following are **planned** and not yet implemented.

**AI / ML / Data Science (planned, feasibility assessed, not implemented)**

| Capability | Assessment |
|---|---|
| Weather-based disruption risk classification | Feasible with historical weather + confirmed disruption event labels. Input feature pipeline already exists in `weather_service.py`. |
| NLP classification of community report descriptions | Feasible with the existing `description` field. A lightweight classifier could auto-validate categories at submission time. |
| Actual bus-delay prediction | Requires a real-time vehicle location feed (GTFS-RT) or historical actual-arrival archives. Neither is currently available. This capability is not planned until the data problem is resolved. |

**AWS deployment (planned)**
Cloud hosting, managed storage for community reports and scalable API serving. Not yet configured.

---

## Data Sources

| Source | Used for |
|---|---|
| Delhi GTFS feed (DTC + DIMTS, v32) | Journey planning, stop search, ETA enrichment |
| Open-Meteo (`open-meteo.com`) | Real-time Delhi weather and environmental risk — free, no API key required |

---

## Licence

> **To be confirmed.** The GTFS feed is published by Delhi Transport Corporation and DIMTS. Redistribution terms must be verified before this repository is made public. See [data/README.md](data/README.md).
