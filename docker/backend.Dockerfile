# WaitWise AI — backend image (FastAPI + GTFS feed).
#
# Layout contract (do not change): application modules live in /app/backend
# and the GTFS feed in /app/data/raw/Version1. The backend resolves its data
# paths as Path(__file__).parent.parent / "data/raw/Version1" (journey_planner,
# transfer_planner) and identically for stops.txt (stop_service), so this
# sibling layout is required for every loader to find the feed.
#
# Required GTFS files (read by the code): stop_times.txt, stops.txt,
# trips.txt, routes.txt, calendar.txt. The remaining feed files (shapes.txt,
# feed_info.txt, agency.txt, __MACOSX/) are excluded via the root
# .dockerignore and are never read by the application.

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/backend
# Install Python dependencies first for layer caching.
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Application code.
COPY backend /app/backend

# GTFS feed — preserved directory layout.
COPY data/raw/Version1 /app/data/raw/Version1

# Non-root runtime user.
RUN useradd --system --no-create-home waitwise \
    && chown -R waitwise:waitwise /app
USER waitwise

# Single Uvicorn worker, by design: the journey/decision endpoints are
# CPU-bound pandas pipelines with in-process GTFS caches; extra workers
# would duplicate both memory and cold-start cost.
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

# Health check against the existing lightweight /health endpoint, which
# returns 200 without loading GTFS data.
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=60s \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).status == 200 else 1)"]
