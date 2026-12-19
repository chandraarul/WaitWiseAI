/**
 * WaitWise AI — typed API client.
 *
 * Thin fetch wrappers around the FastAPI backend.  Every function maps to a
 * single backend endpoint declared in main.py.  No mocks, no fabricated
 * fallbacks: on failure the error propagates to the UI, which renders an
 * explicit error state.
 */

import type {
  DecisionRequest,
  DecisionResponse,
  HealthResponse,
  JourneySearchRequest,
  JourneySearchResponse,
  StopsNearbyResponse,
  ReportSubmitRequest,
  ReportsListResponse,
  TrustScoreResponse,
  CommunityReport,
  StopsSearchResponse,
} from "./types";

const BASE_URL = "http://127.0.0.1:8000";

/** Raised when the backend returns a non-2xx response. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  let resp: Response;

  try {
    resp = await fetch(`${BASE_URL}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new ApiError(
      0,
      "Could not reach the WaitWise AI backend. Confirm the server is running at http://127.0.0.1:8000."
    );
  }

  if (!resp.ok) {
    let detail = `Request failed with status ${resp.status}.`;
    try {
      const body = await resp.json();
      if (body && typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Non-JSON error body; keep the default detail.
    }
    throw new ApiError(resp.status, detail);
  }

  return (await resp.json()) as T;
}

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export function searchStops(
  q: string,
  limit: number = 10
): Promise<StopsSearchResponse> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  return request<StopsSearchResponse>(`/stops/search?${params}`);
}

export function searchJourneys(
  body: JourneySearchRequest
): Promise<JourneySearchResponse> {
  return request<JourneySearchResponse>("/journeys/search", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function evaluateDecision(
  body: DecisionRequest
): Promise<DecisionResponse> {
  return request<DecisionResponse>("/decision/evaluate", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function submitReport(
  body: ReportSubmitRequest
): Promise<CommunityReport> {
  return request<CommunityReport>("/reports", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function listReports(): Promise<ReportsListResponse> {
  return request<ReportsListResponse>("/reports");
}

export function getTrustScore(
  reportId: string
): Promise<TrustScoreResponse> {
  return request<TrustScoreResponse>(
    `/reports/${encodeURIComponent(reportId)}/trust-score`
  );
}

export function getStopsNearby(
  latitude: number,
  longitude: number,
  radiusKm: number = 2.0,
  limit: number = 10
): Promise<StopsNearbyResponse> {
  const params = new URLSearchParams({
    latitude: String(latitude),
    longitude: String(longitude),
    radius_km: String(radiusKm),
    limit: String(limit),
  });
  return request<StopsNearbyResponse>(`/stops/nearby?${params}`);
}
