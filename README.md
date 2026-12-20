# WaitWise AI — Winter Commute Companion (Delhi-NCR)

WaitWise AI answers one question for a commuter standing at a Delhi bus stop in winter: **wait** for the selected bus, or **switch** to a better alternative? It combines the Delhi GTFS timetable, current weather from Open-Meteo, and anonymous commuter reports — and is explicit about what it cannot know.

---

## What this system is — and is not

| Component | Status |
|---|---|
| **WAIT / SWITCH / INSUFFICIENT_DATA recommendations** | Live. A **deterministic, rule-based decision engine** driven solely by scheduled GTFS times and feasibility. Same inputs always produce the same action. |
| **NOAA Palam fog classifier** | **Separate, experimental, offline.** A standalone Logistic Regression baseline trained on historical NOAA station data (`backend/FOG_ML_README.md`). It is **not integrated into any live recommendation** and does not affect WAIT/SWITCH output. |
| **Community reports** | Live but **anonymous and unverified**. They appear as context beside a recommendation and never change the WAIT/SWITCH action. |
| **Live bus tracking** | **None.** No GPS, no GTFS-RT, no vehicle positions. All times are scheduled estimates. |

---

## WAIT vs SWITCH

| Action | Meaning |
|---|---|
| **WAIT** | No feasible alternative arrives meaningfully earlier — stay with the selected bus. |
| **SWITCH** | A viable alternative arrives at least 10 minutes earlier and is still boardable. |
| **INSUFFICIENT_DATA** | Ambiguous — e.g. the scheduled departure already passed with no live data to confirm whether the bus ran. |

Defaults (configurable per request): `min_improvement_mins` 10, `max_wait_mins` 30, `departed_uncertainty_mins` 20. Alternatives are ranked by a transparent multi-criterion heuristic (arrival saving, departure wait, transfer penalty, weather-risk discount) — hand-tuned weights, not learned.

---

## Architecture

```
frontend/   React + Vite SPA (react-router-dom), served by nginx in Docker
  src/pages/            Landing, JourneyPlanner, DecisionResults,
                        CommunityPage, HowItWorks
  src/components/       Nav + StopSearchField, JourneyList, DecisionCard,
                        CommunityReports, TrustScoreDetails
  src/api/client.ts     Typed fetch wrappers; base URL from
                        VITE_API_BASE_URL (fallback http://127.0.0.1:8000)
backend/    FastAPI app (single Uvicorn worker in deployment)
  main.py               Endpoints + CORS (CORS_ALLOWED_ORIGINS)
  journey_service / journey_planner / transfer_planner
                        GTFS direct + one-transfer search, cached pandas loads
  eta_service           Scheduled countdown enrichment
  decision_engine       WAIT/SWITCH rules + ranking (deterministic)
  weather_service       Open-Meteo current conditions + risk classification
  community_service     Anonymous report storage (backend/community_reports.json)
  trust_score           Heuristic 0–100 signal per report
  stop_service          Stop search + nearby lookup (Haversine)
  train_fog_baseline.py, build_hourly_features.py, build_hourly_labels.py
                        Experimental NOAA fog ML pipeline (offline only)
data/raw/Version1/      GTFS feed (see data/README.md)
data/raw/noaa/          NOAA ISD archives (offline ML only)
```

### Frontend routes

| Route | Page |
|---|---|
| `/` | Landing — headline, feature cards, "Plan my journey" CTA |
| `/plan` | Journey planner — origin/destination search, journey list, decide action |
| `/decision` | WAIT/SWITCH result (arrives via router state; safe empty fallback) |
| `/reports` | Community reports — submit and browse |
| `/how-it-works` | Plain-language explanation of the three actions, data sources, limitations |

---

## API endpoints (backend root paths; `/api/*` externally via the nginx proxy)

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check (no GTFS load). |
| `GET` | `/stops/search` | Partial stop-name search. `q` required; `limit` 1–200 (default 10). |
| `GET` | `/stops/nearby` | Stops near a coordinate. `radius_km` ≤ 50 (default 2.0); `limit` ≤ 200. |
| `POST` | `/journeys/search` | Direct + one-transfer journeys with scheduled countdowns. |
| `POST` | `/decision/evaluate` | WAIT/SWITCH/INSUFFICIENT_DATA with reasons, weather context, origin-stop reports. |
| `POST` | `/reports` | Submit an anonymous report (201). Categories: `BUS_MISSING`, `STOP_SKIPPED`, `CROWDING`, `ROUTE_DISRUPTION`, `POOR_VISIBILITY`. Expiry 90 min default, 480 max. |
| `GET` | `/reports` | Active reports, newest first. Optional `route_id`, `stop_id` filters. |
| `GET` | `/reports/{report_id}/trust-score` | Heuristic TrustScore breakdown. |

Interactive docs: `http://localhost:8000/docs` and `/redoc` when running locally.

---

## Setup (local development)

Requirements: Python **3.14.2** (suite-validated), Node.js ≥ 18, GTFS feed at `data/raw/Version1/` (five required files: `stop_times.txt`, `stops.txt`, `trips.txt`, `routes.txt`, `calendar.txt`; excluded from Git).

```bash
# Backend
python -m venv backend/.venv
backend\.venv\Scripts\activate          # Windows
pip install -r backend/requirements.txt
cd backend
uvicorn main:app --reload              # http://localhost:8000

# Frontend (new shell)
cd frontend
npm install
npm run dev                            # http://localhost:5173
```

Frontend API base: `VITE_API_BASE_URL` at build time (`frontend/.env.example` documents it); unset falls back to `http://127.0.0.1:8000`, which matches the local backend. Backend env: only `CORS_ALLOWED_ORIGINS` (comma-separated origins; default `http://localhost:5173`; `allow_credentials=False`).

Cold start: the first journey/decision request after server start loads GTFS lazily and can take ~30–60 s; later requests reuse in-process caches.

### Tests

```bash
cd backend
.venv\Scripts\python.exe -m pytest . --tb=short -q
```

Latest full-suite result: **638 passed, 23 subtests passed, zero failures** (services, APIs, ranking engine, journey-planner helpers, GTFS cache equivalence, fog-ML split/imputation/scaler).

---

## Docker Compose deployment (single EC2)

Deployment files (no other files required): `docker-compose.yml`, `docker/backend.Dockerfile`, `docker/frontend.Dockerfile`, `docker/nginx.conf`, `.dockerignore`.

```bash
docker compose build
docker compose up -d --wait
# Frontend: http://<host>:8080   (nginx serves the SPA and proxies /api/*)
# Smoke test:  curl http://<host>:8080/api/health
```

Behaviour:
- **Backend container:** `python:3.14-slim`, installs `backend/requirements.txt` unchanged, copies `backend/` and the five required GTFS files preserving the `backend/` ↔ `data/raw/Version1` sibling layout the loaders resolve; runs `uvicorn main:app --workers 1` (single worker by design — the pandas pipelines and GTFS caches are per-process); health-checked against `/health`; **not published publicly** (internal compose network only).
- **Frontend container:** multi-stage Node 22 build with `VITE_API_BASE_URL=/api`, then nginx serves `dist/`. `try_files … /index.html` supports the five BrowserRouter routes; `/api/` is proxied to the backend with the prefix stripped (backend routes have no `/api` prefix server-side); long proxy read timeout covers cold-start requests.
- **Report persistence:** `backend/community_reports.json` inside the container — survives restarts, lost on redeploy. Reports expire within ≤ 8 h, so ephemeral storage is acceptable.

Not yet done: image builds/`compose up` are untested (Docker unavailable on the development machine); run the smoke sequence above on the target host first. TLS termination is not configured — add an edge layer before public exposure.

---

## Current limitations

- **Static schedule only / no live bus tracking.** Journey times are GTFS estimates, not positions or actual delays. Past-departure ambiguity yields `INSUFFICIENT_DATA`.
- **Weather is a risk signal, not proof of delay.** `high` risk describes conditions; it does not confirm any bus is late and does not change the action.
- **Community reports are anonymous and unverified.** They never influence WAIT/SWITCH. TrustScore is a freshness/completeness/corroboration heuristic — **not** a probability that a disruption is real.
- **Ranking is hand-tuned**, not trained; it picks the best available alternative, it does not predict which bus arrives first.
- **Fog ML is experimental and offline.** Single station (Palam), Nov 2024–Feb 2025 data, class imbalance (≈ 7 % fog hours), heuristic WMO-code labels; validation PR-AUC 0.931 / February test recall 1.0 at threshold 0.6 — indicative only, not a live capability. See `backend/FOG_ML_README.md`.
- **Cold-start latency** on first search after each backend start.

---

## Planned (not implemented)

| Capability | Note |
|---|---|
| Weather/ML disruption classification beyond the offline baseline | Needs labelled disruption events. |
| Bus-delay prediction | Blocked on GTFS-RT or actual-arrival archives. |
| Connecting report signals to the decision engine | Deliberately deferred. |
| AWS hosting | Compose files are EC2-ready; cloud provisioning not configured. |

---

## Data sources

| Source | Used for |
|---|---|
| Delhi GTFS feed (DTC + DIMTS, v32) | Journey planning, stop search, scheduled ETAs |
| Open-Meteo | Current Delhi weather and environmental risk (keyless) |
| NOAA ISD station 421810-99999 (Palam) | Offline experimental fog-label/feature pipeline only |

## Licence

> **To be confirmed.** GTFS redistribution terms (DTC/DIMTS) must be verified before this repository is made public. See [data/README.md](data/README.md).



## Application Screenshots

### Landing Page

![WaitWise AI landing page](images/landing1.png)

![Landing page features](images/landing2.png)

### Journey Planner

![Journey planner](images/planjourney1.png)

![Journey options](images/planjourney2.png)

![Journey planner results](images/planjourney3.png)

### WAIT / SWITCH Recommendations

![WAIT recommendation](images/decision1.png)

![SWITCH recommendation](images/decision2.png)

### Community Reports

![Community reports](images/report1.png)

![Report submission](images/report2.png)

![Report details](images/report3.png)

### How It Works

![How WaitWise AI works](images/how1.png)

![Data sources and decision logic](images/how2.png)

![Limitations and explanations](images/how3.png)
