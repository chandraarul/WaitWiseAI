# WaitWise AI — Winter Commute Companion for Delhi-NCR

> **WinterHacks submission** · Live at **http://16.176.221.61:8080/**

---

## 1. Project Overview

WaitWise AI is a web application that helps Delhi-NCR commuters make an informed decision at a bus stop during winter disruptions: **wait** for the selected bus, or **switch** to a better alternative. It uses the official Delhi GTFS **scheduled timetable** to find and compare journeys, adds current weather context from Open-Meteo, and surfaces anonymous crowd-sourced stop reports alongside the recommendation. All journey times are **scheduled estimates**; there is no live bus tracking or real-time vehicle data.

---

## 2. Problem Statement

Delhi winters bring dense fog, smog, and near-zero visibility that disrupt bus services without warning. A commuter at a stop in January at 7 am faces a genuinely difficult question: has the bus been delayed? Should I wait longer? Is there an earlier bus I should board instead? Getting that decision wrong means missing a faster option or abandoning a bus that is about to arrive.

---

## 3. Proposed Solution

WaitWise AI addresses that decision point with a **transparent, deterministic recommendation engine** that:

- Searches the Delhi GTFS schedule for direct and one-transfer journeys from the user's origin to destination.
- Enriches each option with a scheduled countdown and feasibility status.
- Applies a multi-criterion heuristic to identify the best feasible alternative.
- Returns a single, explained **WAIT / SWITCH / INSUFFICIENT_DATA** verdict alongside current weather conditions and active community reports.

The engine is fully rule-based. The same inputs always produce the same output. No trained model drives the WAIT/SWITCH decision.

---

## 4. WAIT vs SWITCH vs INSUFFICIENT_DATA

| Verdict | Meaning |
|---|---|
| 🟢 **WAIT** | No feasible alternative arrives meaningfully earlier. Stay with the selected bus. |
| 🟡 **SWITCH** | A viable alternative arrives at least 10 minutes earlier and is still boardable. Consider switching. |
| ⚪ **INSUFFICIENT_DATA** | The situation is ambiguous — the scheduled departure has already passed and there is no live tracking to confirm whether the bus ran. Check on-site signage. |

Weather and community reports appear as **context only**. They never change the WAIT/SWITCH verdict; only scheduled arrival times and feasibility drive the action.

Default thresholds (all configurable per request):

| Parameter | Default | Meaning |
|---|---|---|
| `min_improvement_mins` | 10 min | Minimum earlier arrival required before recommending SWITCH. |
| `max_wait_mins` | 30 min | If selected departure is this far off, an earlier-departing alternative is worth considering. |
| `departed_uncertainty_mins` | 20 min | If the scheduled departure passed more than this long ago, return INSUFFICIENT_DATA. |

---

## 5. Implemented Features

| Feature | Implementation |
|---|---|
| Multi-page React SPA — 5 routes | `frontend/src/pages/` |
| Debounced stop search and GPS nearby lookup | `StopSearchField.tsx`, `GET /stops/search`, `GET /stops/nearby` |
| Direct and one-transfer GTFS journey search | `journey_planner.py`, `transfer_planner.py`, `journey_service.py` |
| Scheduled ETA countdown and feasibility | `eta_service.py` |
| Deterministic WAIT/SWITCH/INSUFFICIENT_DATA decision | `decision_engine.py` |
| Multi-criterion alternative ranking | `decision_engine._score_alternative()`, `_find_best_alternative()` |
| Real-time weather risk (Open-Meteo, keyless) | `weather_service.py` |
| Anonymous community disruption reports | `community_service.py`, `backend/community_reports.json` |
| Heuristic TrustScore per report (0–100) | `trust_score.py` |
| In-process GTFS caching (endpoint + relevant-trip caches) | `transfer_planner.py` |
| Docker Compose deployment, nginx reverse proxy | `docker-compose.yml`, `docker/` |
| Deployed live on AWS EC2 | http://16.176.221.61:8080/ |

---

## 6. System Architecture

```mermaid
flowchart TD
    subgraph Client["User's Browser"]
        SPA["React + Vite SPA\n5 pages: Landing · Plan · Decision · Reports · How it Works"]
    end

    subgraph EC2["AWS EC2 Instance"]
        subgraph Compose["Docker Compose"]
            subgraph FE["Frontend Container (nginx:1.27-alpine, port 8080)"]
                NGINX["Nginx\n• Serves /usr/share/nginx/html (SPA dist)\n• /assets/ → long cache\n• /* → /index.html (BrowserRouter fallback)\n• /api/* → strips /api, proxies to backend:8000"]
            end

            subgraph BE["Backend Container (python:3.14-slim, internal port 8000)"]
                UVICORN["Uvicorn — 1 worker\nFastAPI app (main.py)"]
                JP["journey_planner.py\ntransfer_planner.py\njourney_service.py\n— GTFS direct + 1-transfer search\n— in-process stop/trip caches"]
                ETA["eta_service.py\n— scheduled countdown & feasibility"]
                DE["decision_engine.py\n— deterministic WAIT/SWITCH/INSUFFICIENT_DATA\n— multi-criterion ranking"]
                WS["weather_service.py\n— Open-Meteo current conditions\n— risk: low / moderate / high"]
                CS["community_service.py + trust_score.py\n— anonymous reports, heuristic TrustScore"]
            end

            GTFS[("data/raw/Version1/\nstop_times.txt 116 MB\nstops.txt · trips.txt\nroutes.txt · calendar.txt")]
            REPORTS[("backend/community_reports.json\n— ephemeral local JSON store")]
        end
    end

    WEATHER[("Open-Meteo API\napi.open-meteo.com\n— free, no key")]

    Client -- "HTTP :8080" --> NGINX
    NGINX -- "proxy /api/ → :8000" --> UVICORN
    UVICORN --> JP
    UVICORN --> ETA
    UVICORN --> DE
    UVICORN --> WS
    UVICORN --> CS
    JP -- "pd.read_csv (chunked, cached)" --> GTFS
    CS -- "atomic JSON write" --> REPORTS
    WS -- "urllib HTTPS" --> WEATHER
    JP --> ETA --> DE
    WS -. "context (displayed alongside verdict)" .-> UVICORN
    CS -. "context (displayed alongside verdict)" .-> UVICORN
```

---

## 7. How the Application Works

1. **Landing page** — the commuter lands at `/` and taps "Plan my journey."
2. **Journey Planner (`/plan`)** — enters origin and destination stop names (debounced GTFS search or GPS nearby). Taps "Find journeys."
3. The frontend posts to `POST /api/journeys/search`. The backend scans the GTFS feed for direct and one-transfer options (using in-process caches after the first request), enriches each with a countdown timer and feasibility flag, and returns up to 10 ranked results.
4. The commuter selects a journey and taps "Should I wait or switch?" The frontend posts to `POST /api/decision/evaluate`.
5. The backend fetches current Delhi weather from Open-Meteo, retrieves active community reports for the origin stop, runs the deterministic decision engine, and returns a WAIT / SWITCH / INSUFFICIENT_DATA verdict with reasons.
6. **Decision Results (`/decision`)** — the verdict is displayed prominently with the journey comparison, weather context, and community reports alongside.
7. **Community Reports (`/reports`)** — commuters can read active reports and submit their own anonymous observations.
8. **How it Works (`/how-it-works`)** — plain-language explanation of the three verdicts, data sources, and limitations.

---

## 8. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite 5, TypeScript, react-router-dom v7 |
| Backend | Python 3.14, FastAPI 0.168, Uvicorn 0.58 (1 worker) |
| Data processing | pandas 3.1, numpy 2.5 |
| Weather | Open-Meteo (keyless REST API, `urllib`) |
| Reverse proxy | nginx 1.27 |
| Containerisation | Docker Compose (2 containers) |
| Hosting | AWS EC2 (single instance) |
| Testing | pytest 9.2 |

---

## 9. AWS Deployment

The application runs on a single AWS EC2 instance using Docker Compose. There are no additional AWS services (no RDS, ALB, ECS, or managed services).

```
EC2 instance
└── Docker Compose
    ├── waitwise-frontend  (nginx:1.27-alpine)
    │     • Builds React SPA with VITE_API_BASE_URL=/api
    │     • Serves static files on port 80 (host-mapped to 8080)
    │     • Proxies /api/* to the backend container
    └── waitwise-backend   (python:3.14-slim)
          • FastAPI + Uvicorn, 1 worker, internal port 8000
          • GTFS feed baked into the image at /app/data/raw/Version1
          • community_reports.json written inside the container
          • Health-checked via GET /health before the frontend starts
```

**Ports:** only host port `8080` is exposed; the backend is internal to the compose network and not reachable from outside.

**Community reports** are stored in `backend/community_reports.json` inside the backend container. They survive process restarts but are lost on redeploy. All reports expire within ≤ 8 hours by default, so this is acceptable.

**Live URL:** http://16.176.221.61:8080/

---

## 10. Screenshots

### Landing Page

![Landing page — hero](images/landing1.png)
*The entry point for commuters — headline, three feature cards, and a "Plan my journey" call to action.*

![Landing page — features section](images/landing2.png)
*Feature-card section explaining the three signals: Delhi bus schedule, live weather risk, and commuter reports.*

### Journey Planning

![Journey planner — stop search](images/planjourney1.png)
*Searching for origin and destination stops by name (debounced GTFS search).*

![Journey planner — journey results](images/planjourney2.png)
*Scheduled journey options with departure/arrival times, duration, and a "Should I wait or switch?" trigger.*

![Journey planner — journey selected](images/planjourney3.png)
*A journey selected and ready for the WAIT/SWITCH evaluation.*

### WAIT / SWITCH Decisions

![WAIT recommendation](images/decision1.png)
*A WAIT verdict: no feasible alternative arrives meaningfully earlier; the selected journey is confirmed.*

![SWITCH recommendation](images/decision2.png)
*A SWITCH verdict: an alternative arrives earlier, with a plain-language comparison of departure and arrival times.*

### Community Reports

![Community reports — active reports](images/report1.png)
*Anonymous commuter observations — browse active reports with TrustScore breakdowns.*

![Community reports — submission form](images/report2.png)
*Submitting an anonymous disruption report with an optional route and stop ID.*

![Community reports — TrustScore detail](images/report3.png)
*Expanded TrustScore breakdown: freshness, corroboration, and completeness components.*

### How It Works

![How it works — recommendations explained](images/how1.png)
*Plain-language explanation of WAIT, SWITCH and INSUFFICIENT_DATA; data sources; and honest limitations.*

![How it works — data sources table](images/how2.png)
*Data-sources section: Delhi GTFS schedule, Open-Meteo weather, and community reports.*

![How it works — limitations](images/how3.png)
*Honest limitations section — no live bus tracking, unverified reports, heuristic ranking.*

### AWS Deployment

![EC2 instance running Docker Compose](images/EC2.png)
*The EC2 instance serving WaitWise AI via Docker Compose.*

![EC2 instance detail view](images/instance1.png)
*EC2 instance detail — instance type, public IP, and running state.*

![EC2 Instances console](images/Instances.png)
*AWS EC2 Instances console showing the running deployment.*

**Demo video:** `<!-- TODO: add YouTube or Loom link -->`

---

## 11. Local Setup and Execution

### Prerequisites

- Python **3.14** (or ≥ 3.10 with `zoneinfo` and structural pattern matching)
- Node.js **≥ 18** and npm
- Delhi GTFS feed at `data/raw/Version1/` (see [data/README.md](data/README.md))

### Backend

```bash
python -m venv backend/.venv

# Windows
backend\.venv\Scripts\activate
# macOS / Linux
source backend/.venv/bin/activate

pip install -r backend/requirements.txt
cd backend
uvicorn main:app --reload
# → http://localhost:8000  (Swagger UI: /docs)
```

### Frontend

```bash
cd frontend
npm install
npm run dev
# → http://localhost:5173
```

The frontend reads `VITE_API_BASE_URL` at build time (see `frontend/.env.example`). When unset it falls back to `http://127.0.0.1:8000`.

### Docker Compose (production-equivalent)

```bash
docker compose build
docker compose up -d --wait
# → http://localhost:8080
```

Smoke test:

```bash
curl http://localhost:8080/api/health
```

---

## 12. Dataset Requirements

The Delhi GTFS feed is **not committed to Git** (licence and size constraints). Place the following five files at `data/raw/Version1/` before starting the backend:

| File | Size (approx.) | Purpose |
|---|---|---|
| `stop_times.txt` | 116 MB | All stop-level departure/arrival times |
| `stops.txt` | 432 KB | Stop names, IDs, coordinates |
| `trips.txt` | 5.2 MB | Trip → route and service mapping |
| `routes.txt` | 220 KB | Route names |
| `calendar.txt` | < 1 KB | Service operating days |

The backend returns HTTP 503 on any journey or stop endpoint if these files are absent.

**First-request latency:** the GTFS data is loaded lazily on the first journey/decision request. Expect ~30–60 s for that first call; subsequent requests use in-process caches and are much faster.

---

## 13. API Overview

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check (no GTFS load; suitable as container health check). |
| `GET` | `/stops/search` | Partial stop-name search. `q` required; `limit` 1–200 (default 10). |
| `GET` | `/stops/nearby` | Stops near a GPS coordinate. `radius_km` ≤ 50; `limit` ≤ 200. |
| `POST` | `/journeys/search` | Direct + one-transfer journeys with scheduled ETA enrichment. |
| `POST` | `/decision/evaluate` | WAIT / SWITCH / INSUFFICIENT_DATA with reasons, weather context, and origin-stop community reports. |
| `POST` | `/reports` | Submit an anonymous disruption report. Expires in 90 min by default (max 8 h). |
| `GET` | `/reports` | Retrieve active reports (newest-first). Optional `route_id` / `stop_id` filters. |
| `GET` | `/reports/{report_id}/trust-score` | Heuristic TrustScore (0–100) for a specific report. |

Interactive docs at `http://localhost:8000/docs` and `/redoc` when running locally.

---

## 14. Testing

The backend has a comprehensive pytest suite covering all services and API contracts.

```bash
cd backend
python -m pytest . --tb=short -q
```

**Latest verified result: 638 passed, 23 subtests passed, 0 failures** (run during this development session).

Test files and their scope:

| File | Scope |
|---|---|
| `test_api_decision.py` | Decision API contract, weather failure handling, community reports in response |
| `test_api_cors.py` | CORS middleware and preflight behaviour |
| `test_api_reports.py` | Report submission and retrieval endpoints |
| `test_api_stops.py` / `test_api_stops_nearby.py` | Stop search and nearby endpoints |
| `test_api_trust_score.py` | TrustScore endpoint |
| `test_decision_engine.py` | WAIT/SWITCH/INSUFFICIENT_DATA engine rules |
| `test_ranking_engine.py` | Multi-criterion alternative ranking |
| `test_journey_planner.py` | GTFS time-conversion helpers and rollover behaviour |
| `test_gtfs_caching.py` | GTFS cache equivalence, endpoint-scan consolidation |
| `test_community_service.py` | Report storage, expiry, filtering |
| `test_trust_score.py` | TrustScore heuristic components |
| `test_stop_service.py` | Stop search and Haversine distance |
| `test_weather_service.py` | Weather classification and API-failure handling |
| `test_fog_pipeline.py` | Fog-ML baseline split, imputation, and scaler (offline only) |

---

## 15. Current Limitations

**No live bus tracking.** All journey times are GTFS scheduled estimates. The system cannot determine whether a bus has been delayed, cancelled, or is running early.

**Past-departure ambiguity.** When the scheduled departure has already passed, the engine returns `INSUFFICIENT_DATA` rather than guessing.

**Weather is contextual, not causal.** A `high` weather risk means conditions are adverse; it does not confirm any specific bus is delayed and does not change the WAIT/SWITCH action.

**Community reports are anonymous and unverified.** A single report does not confirm a disruption. TrustScore is a freshness/completeness/corroboration heuristic — it is **not** a calibrated probability that a disruption is real.

**Decision ranking is hand-tuned.** The multi-criterion ranking weights (arrival saving, departure wait, transfer penalty, weather-risk discount) are human-set constants, not learned from data.

**Cold-start latency.** The first journey/decision request after a backend restart loads 116 MB of GTFS data from disk. Expect ~30–60 s for that first call.

**Ephemeral community reports.** `community_reports.json` lives inside the Docker container. Reports survive process restarts but are lost on redeploy. This is intentional; all reports expire within ≤ 8 hours anyway.

**Single-instance deployment.** The application runs one Uvicorn worker on a single EC2 instance. It is not horizontally scalable in its current form; each additional worker would duplicate the in-process GTFS caches.

---

## 16. Future Improvements

| Capability | Status |
|---|---|
| Weather-driven disruption risk model | Feasible with labelled disruption events; feature pipeline exists |
| NLP report categorisation | Feasible; `description` text is available |
| Connecting community reports to WAIT/SWITCH logic | Intentionally deferred |
| Bus-delay prediction | Requires GTFS-RT or historical actual-arrival data — neither available |
| Persistent report storage (database or S3) | Needed for multi-instance deployment |
| TLS / HTTPS | Requires a domain and certificate; not yet configured |
| Transfer-path merge optimisation | Column projection before the cross-product merge to reduce peak RAM |

---

## 17. Data Sources

| Source | Used for | Key detail |
|---|---|---|
| Delhi GTFS feed (DTC + DIMTS, v32) | Journey planning, stop search, scheduled ETAs | Static schedule; not live |
| Open-Meteo (`api.open-meteo.com`) | Current Delhi weather and environmental risk | Free, no API key required |
| NOAA ISD station 421810-99999 (Palam, Delhi) | Offline experimental fog-label/feature pipeline only | Not integrated into the live application |

---

## 18. AI Development Tools Used

This project was developed with assistance from **Kiro** (Amazon's AI coding assistant) for:

- Backend architecture design and FastAPI implementation
- Frontend React component development and routing
- Decision-engine design, ranking logic, and test coverage
- Docker Compose deployment configuration
- GTFS caching optimisation
- Experimental NOAA fog ML baseline (offline, not integrated)

All generated code was reviewed, tested, and verified by the project author. No LLM agents, multi-agent frameworks, or automated code deployment pipelines were used.

---

## Licence

> **To be confirmed.** The GTFS feed is published by Delhi Transport Corporation and DIMTS. Redistribution terms must be verified before this repository is made public. See [data/README.md](data/README.md).
