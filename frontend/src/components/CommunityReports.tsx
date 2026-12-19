import { useEffect, useState } from "react";
import type {
  CommunityReport,
  ReportCategory,
} from "../api/types";
import { listReports, submitReport, ApiError } from "../api/client";
import TrustScoreDetails from "./TrustScoreDetails";

const CATEGORIES: { value: ReportCategory; label: string }[] = [
  { value: "BUS_MISSING", label: "Bus missing" },
  { value: "STOP_SKIPPED", label: "Stop skipped" },
  { value: "CROWDING", label: "Crowding" },
  { value: "ROUTE_DISRUPTION", label: "Route disruption" },
  { value: "POOR_VISIBILITY", label: "Poor visibility" },
];

const DESCRIPTION_MAX = 500;

function timeAgo(iso: string): string {
  const then = new Date(iso);
  if (isNaN(then.getTime())) return iso;
  const mins = Math.max(0, Math.round((Date.now() - then.getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  return `${Math.round(mins / 60)} h ago`;
}

function expiresIn(iso: string): string {
  const until = new Date(iso);
  if (isNaN(until.getTime())) return "";
  const mins = Math.round((until.getTime() - Date.now()) / 60000);
  if (mins <= 0) return "expired";
  if (mins < 60) return `expires in ~${mins} min`;
  return `expires in ~${Math.round(mins / 60)} h`;
}

/**
 * Community delay reporting: submit an unverified observation and view the
 * active-report list from GET /reports.  The list refreshes after a
 * successful submission.  No identities, no verification, no scoring.
 */
export default function CommunityReports() {
  const [category, setCategory] = useState<ReportCategory>("BUS_MISSING");
  const [description, setDescription] = useState("");
  const [routeId, setRouteId] = useState("");
  const [stopId, setStopId] = useState("");

  const [reports, setReports] = useState<CommunityReport[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [listDisclaimer, setListDisclaimer] = useState<string | null>(null);
  const [openTrustId, setOpenTrustId] = useState<string | null>(null);

  async function refresh() {
    setListLoading(true);
    setListError(null);
    try {
      const resp = await listReports();
      setReports(resp.reports);
      setListDisclaimer(resp.disclaimer);
    } catch (err) {
      setListError(
        err instanceof ApiError
          ? err.detail
          : "Could not load community reports."
      );
    } finally {
      setListLoading(false);
    }
  }

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const resp = await listReports();
        if (!mounted) return;
        setReports(resp.reports);
        setListDisclaimer(resp.disclaimer);
      } catch (err) {
        if (!mounted) return;
        setListError(
          err instanceof ApiError
            ? err.detail
            : "Could not load community reports."
        );
      } finally {
        if (mounted) setListLoading(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  const trimmed = description.trim();
  const canSubmit = trimmed.length > 0 && !submitting;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;
    setSubmitting(true);
    setSubmitError(null);
    setSuccess(null);
    try {
      const created = await submitReport({
        category,
        description: trimmed,
        ...(routeId.trim() ? { route_id: routeId.trim() } : {}),
        ...(stopId.trim() ? { stop_id: stopId.trim() } : {}),
      });
      setSuccess(
        `Report submitted — thank you. It stays active until ${
          created.expires_at ? new Date(created.expires_at).toLocaleTimeString() : "it expires"
        }.`
      );
      setDescription("");
      setRouteId("");
      setStopId("");
      await refresh();
    } catch (err) {
      setSubmitError(
        err instanceof ApiError
          ? err.detail
          : "Report submission failed unexpectedly."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="panel reports-panel">
      <div className="section-header">
        <h2>Community reports</h2>
        <span className="schedule-badge muted">Unverified · crowd-sourced</span>
      </div>
      <p className="section-note">
        Share what you are seeing at your stop. Reports are anonymous
        observations for other commuters — they never confirm a disruption on
        their own.
      </p>

      {/* ------------------------------------------------ submission form */}
      <form className="report-form" onSubmit={handleSubmit}>
        <div className="category-chip-row" role="radiogroup" aria-label="Report category">
          {CATEGORIES.map((c) => (
            <button
              key={c.value}
              type="button"
              role="radio"
              aria-checked={category === c.value}
              className={"category-chip" + (category === c.value ? " selected" : "")}
              onClick={() => setCategory(c.value)}
            >
              {c.label}
            </button>
          ))}
        </div>

        <textarea
          className="report-textarea"
          value={description}
          maxLength={DESCRIPTION_MAX}
          placeholder="What are you seeing? e.g. The 09:15 bus has not arrived."
          onChange={(e) => setDescription(e.target.value)}
          rows={2}
          aria-label="Report description"
        />

        <div className="report-optional-grid">
          <input
            className="report-optional-input"
            value={routeId}
            placeholder="Route (optional)"
            onChange={(e) => setRouteId(e.target.value)}
            aria-label="Route ID (optional)"
          />
          <input
            className="report-optional-input"
            value={stopId}
            placeholder="Stop (optional)"
            onChange={(e) => setStopId(e.target.value)}
            aria-label="Stop ID (optional)"
          />
        </div>

        <button
          type="submit"
          className="primary-action slim"
          disabled={!canSubmit}
        >
          {submitting ? "Submitting…" : "Submit report"}
        </button>

        {success && <p className="report-success">{success}</p>}
        {submitError && <p className="field-error">{submitError}</p>}
      </form>

      {/* ------------------------------------------------ active reports */}
      <div className="report-list-block">
        <h3 className="report-list-title">Active reports</h3>

        {listLoading && <p className="field-hint">Loading community reports…</p>}

        {listError && (
          <div className="report-load-error">
            <p className="field-error">{listError}</p>
            <button type="button" className="ghost-button" onClick={refresh}>
              Retry
            </button>
          </div>
        )}

        {!listLoading && !listError && reports.length === 0 && (
          <p className="weather-unavailable">
            No active community reports right now.
          </p>
        )}

        {!listLoading && !listError && reports.length > 0 && (
          <>
            <ul className="report-list">
              {reports.map((r) => (
                <li key={r.report_id} className="report-item">
                  <div className="report-top">
                    <span className="report-category">
                      {CATEGORIES.find((c) => c.value === r.category)?.label ??
                        r.category}
                    </span>
                    <span className="report-age">
                      {timeAgo(r.created_at)}
                      {r.expires_at ? ` · ${expiresIn(r.expires_at)}` : ""}
                    </span>
                  </div>
                  <p className="report-desc">{r.description}</p>
                  {(r.route_id || r.stop_id) && (
                    <p className="report-meta mono">
                      {r.route_id ? `route ${r.route_id}` : null}
                      {r.route_id && r.stop_id ? " · " : null}
                      {r.stop_id ? `stop ${r.stop_id}` : null}
                    </p>
                  )}

                  <button
                    type="button"
                    className="ghost-button trust-toggle"
                    aria-expanded={openTrustId === r.report_id}
                    onClick={() =>
                      setOpenTrustId(
                        openTrustId === r.report_id ? null : r.report_id
                      )
                    }
                  >
                    {openTrustId === r.report_id
                      ? "Hide trust details"
                      : "View trust details"}
                  </button>

                  {openTrustId === r.report_id && (
                    <TrustScoreDetails key={r.report_id} reportId={r.report_id} />
                  )}
                </li>
              ))}
            </ul>
            {listDisclaimer && (
              <p className="disclaimer-text">{listDisclaimer}</p>
            )}
          </>
        )}
      </div>
    </section>
  );
}
