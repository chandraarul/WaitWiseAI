/**
 * WaitWise AI — API type definitions.
 *
 * Every interface below mirrors a Pydantic model or JSON response shape
 * declared in backend/main.py.  No field is invented: field names and
 * optionality are taken directly from the backend schemas.
 */

// ---------------------------------------------------------------------------
// GET /health
// ---------------------------------------------------------------------------

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  note: string;
}

// ---------------------------------------------------------------------------
// GET /stops/search
// ---------------------------------------------------------------------------

export interface StopResult {
  stop_id: string;
  stop_code: string;
  stop_name: string;
  stop_lat: number | null;
  stop_lon: number | null;
}

export interface StopsSearchResponse {
  query: string;
  total: number;
  stops: StopResult[];
  data_note: string;
}

// ---------------------------------------------------------------------------
// POST /journeys/search
// ---------------------------------------------------------------------------

export type ScheduledStatus =
  | "upcoming"
  | "departed"
  | "completed"
  | "unknown";

export interface JourneyOption {
  journey_type: "direct" | "one_transfer";
  origin_stop_id: string;
  destination_stop_id: string;
  departure_datetime: string;
  arrival_datetime: string;
  journey_minutes: number;
  route_details: string;
  transfer_stop: string | null;
  transfer_wait_minutes: number;
  first_trip_id: string;
  second_trip_id: string | null;
  eta_reference_time: string;
  mins_to_departure: number | null;
  mins_to_arrival: number | null;
  departure_passed: boolean;
  arrival_passed: boolean;
  is_feasible: boolean;
  scheduled_status: ScheduledStatus;
}

export interface JourneySearchRequest {
  origin_id: string;
  destination_id: string;
  current_datetime?: string;
  max_results?: number;
}

export interface JourneySearchResponse {
  origin_id: string;
  destination_id: string;
  reference_time: string;
  journey_count: number;
  data_note: string;
  journeys: JourneyOption[];
}

export interface NearbyStopResult {
  stop_id: string;
  stop_code: string;
  stop_name: string;
  stop_lat: number | null;
  stop_lon: number | null;
  distance_km: number;
}

export interface StopsNearbyResponse {
  latitude: number;
  longitude: number;
  radius_km: number;
  total: number;
  stops: NearbyStopResult[];
  data_note: string;
}

// ---------------------------------------------------------------------------
// POST /reports and GET /reports
// ---------------------------------------------------------------------------

export type ReportCategory = CommunityReport["category"];

export interface ReportSubmitRequest {
  category: ReportCategory;
  description: string;
  route_id?: string;
  stop_id?: string;
}

export interface ReportsListResponse {
  reports: CommunityReport[];
  total: number;
  filters_used: { route_id: string | null; stop_id: string | null };
  disclaimer: string;
}

// ---------------------------------------------------------------------------
// GET /reports/{report_id}/trust-score
// ---------------------------------------------------------------------------

export type TrustLevel = "low" | "moderate" | "high";

export interface TrustScoreResponse {
  report_id: string;
  trust_score: number;
  trust_level: TrustLevel;
  components: {
    base: number;
    freshness: number;
    corroboration: number;
    completeness: number;
  };
  freshness: {
    age_minutes: number | null;
    assessment: string;
  };
  corroboration: {
    corroborating_count: number;
    note: string;
  };
  completeness: {
    has_route_id: boolean;
    has_stop_id: boolean;
    missing_fields: string[];
  };
  factors_increased: string[];
  factors_reduced: string[];
  explanation: string;
  limitations: string[];
}

// ---------------------------------------------------------------------------
// POST /decision/evaluate
// ---------------------------------------------------------------------------

export type DecisionAction = "WAIT" | "SWITCH" | "INSUFFICIENT_DATA";

export interface JourneySummary {
  journey_type: string;
  route_details: string;
  departure_datetime: string | null;
  arrival_datetime: string | null;
  journey_minutes: number | null;
  transfer_stop: string | null;
  transfer_wait_minutes: number | null;
  mins_to_departure: number | null;
  mins_to_arrival: number | null;
  is_feasible: boolean;
  scheduled_status: string;
  departure_passed: boolean;
}

export interface BestAlternative {
  index: number;
  summary: JourneySummary;
  arrival_improvement_mins: number | null;
  ranking_reasons: string[];
}

export interface WeatherContext {
  available: boolean;
  risk_level: "low" | "moderate" | "high" | null;
  risk_reasons: string[];
  risk_disclaimer: string;
  condition_summary: string | null;
}

export interface CommunityReport {
  report_id: string;
  category:
    | "BUS_MISSING"
    | "STOP_SKIPPED"
    | "CROWDING"
    | "ROUTE_DISRUPTION"
    | "POOR_VISIBILITY";
  route_id: string | null;
  stop_id: string | null;
  description: string;
  created_at: string;
  expires_at: string;
  status: string;
  disclaimer: string;
}

export interface DecisionRequest {
  origin_id: string;
  destination_id: string;
  selected_index: number;
  current_datetime?: string;
  max_wait_mins?: number;
}

export interface DecisionResponse {
  action: DecisionAction;
  selected_journey:
    | { index: number; summary: JourneySummary }
    | null;
  best_alternative: BestAlternative | null;
  reasons: string[];
  uncertainty_note: string | null;
  weather_context: WeatherContext;
  thresholds_used: {
    max_wait_mins: number;
    min_improvement_mins: number;
    departed_uncertainty_mins: number;
    weight_arrival_improvement: number;
    weight_departure_wait: number;
    penalty_transfer: number;
    weather_wait_discount: number;
  };
  data_limitations: string[];
  community_reports: CommunityReport[];
  origin_id: string;
  destination_id: string;
  selected_index: number;
  reference_time: string;
  journey_count: number;
}
