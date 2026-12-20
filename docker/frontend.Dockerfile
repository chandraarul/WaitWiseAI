# WaitWise AI — frontend image (multi-stage: Vite build -> nginx).
#
# Stage 1 builds the React SPA with the backend API addressed under the
# /api prefix; stage 2 serves the static bundle and proxies /api/* to the
# backend container via nginx.

FROM node:22-alpine AS build

WORKDIR /app

# Install dependencies first for layer caching (lockfile is committed).
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Build with the deployed API base URL baked in.
# client.ts strips trailing slashes and falls back to
# http://127.0.0.1:8000 only when this variable is unset.
COPY frontend /app/frontend
WORKDIR /app/frontend
ENV VITE_API_BASE_URL=/api
RUN npm run build

# ---- Runtime stage ---------------------------------------------------------

FROM nginx:1.27-alpine

COPY --from=build /app/frontend/dist /usr/share/nginx/html
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=10s \
    CMD ["wget", "-q", "--spider", "http://127.0.0.1/"]
