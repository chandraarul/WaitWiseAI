import { useCallback, useEffect, useState } from "react";
import type { TrustScoreResponse } from "../api/types";
import { getTrustScore, ApiError } from "../api/client";

interface TrustScoreDetailsProps {
  reportId: string;
}

const LEVEL_LABEL: Record<string, string> = {
  low: "Low signal",
  moderate: "Moderate signal",
  high: "High signal",
};

/**
 * Lazily fetched trust details for a single community report.  The parent
 * renders this component only when the commuter expands a report, so no
 * trust-score requests are made for reports the user never opens.
 *
 * The score is presented exactly as the backend defines it: a transparent
 * heuristic signal, never a calibrated probability, and never proof that a
 * disruption is real.
 */
export default function TrustScoreDetails({ reportId }: TrustScoreDetailsProps) {
  const [data, setData] = useState<TrustScoreResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await getTrustScore(reportId);
      setData(resp);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Could not load trust details for this report."
      );
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return <p className="field-hint trust-loading">Checking trust details…</p>;
  }

  if (error) {
    return (
      <div className="report-load-error">
        <p className="field-error">{error}</p>
        <button type="button" className="ghost-button" onClick={load}>
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  const bars: { label: string; points: number }[] = [
    { label: "Base", points: data.components.base },
    { label: "Freshness", points: data.components.freshness },
    { label: "Corroboration", points: data.components.corroboration },
    { label: "Completeness", points: data.components.completeness },
  ];

  return (
    <div className="trust-details">
      <p className="trust-heuristic-note">
        TrustScore is a heuristic signal about this report — not a calibrated
        probability that it is true. A high score is never proof of a
        disruption.
      </p>

      <div className="trust-score-row">
        <div className="trust-score-value">
          <span className="trust-score-number">{data.trust_score}</span>
          <span className="trust-score-denominator">/ 100</span>
        </div>
        <span className={"trust-level-pill level-" + data.trust_level}>
          {LEVEL_LABEL[data.trust_level] ?? data.trust_level}
        </span>
      </div>

      <div className="trust-bars">
        {bars.map((b) => (
          <div className="trust-bar" key={b.label}>
            <span className="trust-bar-label">{b.label}</span>
            <div className="trust-bar-track">
              <div
                className="trust-bar-fill"
                style={{ width: `${Math.max(0, Math.min(100, b.points))}%` }}
              />
            </div>
            <span className="trust-bar-points mono">{b.points} pts</span>
          </div>
        ))}
      </div>

      <div className="trust-breakdown">
        <p className="trust-line">
          <span className="trust-line-label">Freshness</span>
          {data.freshness.age_minutes !== null
            ? `reported ${Math.round(data.freshness.age_minutes)} min ago`
            : "submission time unknown"}{" "}
          — {data.freshness.assessment}
        </p>
        <p className="trust-line">
          <span className="trust-line-label">Corroboration</span>
          {data.corroboration.corroborating_count} similar active report(s).{" "}
          {data.corroboration.note}
        </p>
        <p className="trust-line">
          <span className="trust-line-label">Completeness</span>
          route {data.completeness.has_route_id ? "provided" : "missing"} ·
          stop {data.completeness.has_stop_id ? "provided" : "missing"}
          {data.completeness.missing_fields.length > 0 &&
            ` · missing: ${data.completeness.missing_fields.join(", ")}`}
        </p>
      </div>

      {(data.factors_increased.length > 0 ||
        data.factors_reduced.length > 0) && (
        <div className="trust-factors">
          {data.factors_increased.length > 0 && (
            <div className="trust-factor-col">
              <h4>Raised the score</h4>
              <ul>
                {data.factors_increased.map((f, i) => (
                  <li key={i}>{f}</li>
                ))}
              </ul>
            </div>
          )}
          {data.factors_reduced.length > 0 && (
            <div className="trust-factor-col reduced">
              <h4>Held the score down</h4>
              <ul>
                {data.factors_reduced.map((f, i) => (
                  <li key={i}>{f}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <p className="trust-explanation">{data.explanation}</p>

      <details className="limitations">
        <summary>TrustScore limitations</summary>
        <ul>
          {data.limitations.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ul>
      </details>
    </div>
  );
}
