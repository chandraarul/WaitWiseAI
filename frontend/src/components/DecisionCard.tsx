import type { DecisionResponse } from "../api/types";

interface DecisionCardProps {
  decision: DecisionResponse;
}

const actionClass: Record<string, string> = {
  WAIT: "action-wait",
  SWITCH: "action-switch",
  INSUFFICIENT_DATA: "action-insufficient",
};

const actionHeadline: Record<string, string> = {
  WAIT: "Wait for your bus",
  SWITCH: "Switch to the alternative",
  INSUFFICIENT_DATA: "Not enough data to decide",
};

const actionEmoji: Record<string, string> = {
  WAIT: "🟢",
  SWITCH: "🟡",
  INSUFFICIENT_DATA: "⚪",
};

const riskTone: Record<string, string> = {
  low: "risk-low",
  moderate: "risk-moderate",
  high: "risk-high",
};

const riskEmoji: Record<string, string> = {
  low: "🟢",
  moderate: "🟡",
  high: "🔴",
};

const categoryLabels: Record<string, string> = {
  BUS_MISSING: "Bus missing",
  STOP_SKIPPED: "Stop skipped",
  CROWDING: "Crowding",
  ROUTE_DISRUPTION: "Route disruption",
  POOR_VISIBILITY: "Poor visibility",
};

function formatTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function timeAgo(iso: string): string {
  const then = new Date(iso);
  if (isNaN(then.getTime())) return "";
  const mins = Math.max(
    0,
    Math.round((Date.now() - then.getTime()) / 60000)
  );
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  return `${Math.round(mins / 60)} h ago`;
}

/* ---------------------------------------------------------------------------
   Plain-language presentation helpers
   ---------------------------------------------------------------------------
   The backend attaches ranking_reasons strings that include internal score
   fragments such as "(+60.0 pts)" or "(-5.0 pts departure-wait penalty)".
   Commuters should never see raw points, so the parenthetical score clauses
   are stripped here — presentation only; the API contract is untouched. */

const SCORE_PARENTHETICAL =
  /\s*\([^)]*?[+\-\u2212]?\d+(?:\.\d+)?\s*(?:pts|points)[^)]*\)/gi;

function plainReason(raw: string): string | null {
  let s = raw.replace(SCORE_PARENTHETICAL, "");
  s = s.replace(/\s{2,}/g, " ").trim();
  if (!s) return null;
  s = s.charAt(0).toUpperCase() + s.slice(1);
  if (!/\.$/.test(s)) s += ".";
  return s;
}

/* Whole-minute delta between two ISO datetimes, or null when unparsable. */
function minutesBetween(
  earlierIso: string | null | undefined,
  laterIso: string | null | undefined
): number | null {
  if (!earlierIso || !laterIso) return null;
  const a = new Date(earlierIso);
  const b = new Date(laterIso);
  if (isNaN(a.getTime()) || isNaN(b.getTime())) return null;
  return Math.round((b.getTime() - a.getTime()) / 60000);
}

function plural(mins: number): string {
  return Math.abs(mins) === 1 ? "minute" : "minutes";
}

/**
 * The primary WAIT/SWITCH recommendation card.
 *
 * Visual hierarchy:
 *   1. Big verdict (WAIT / SWITCH) with colour and icon
 *   2. Journey at-a-glance: selected vs alternative side-by-side
 *   3. Arrival uncertainty callout (if present)
 *   4. Reasons list
 *   5. Weather risk pill + summary
 *   6. Community reports (supporting signal, clearly marked unverified)
 *   7. Data limitations (collapsed)
 */
export default function DecisionCard({ decision }: DecisionCardProps) {
  const wx = decision.weather_context;
  const sel = decision.selected_journey?.summary ?? null;
  const alt = decision.best_alternative;

  /* ---------------------------------------------------------------------------
     Single canonical arrival-difference figure for every user-facing surface
     (heading chip, bullet list, plain-language note).

     Source of truth: backend-provided arrival_improvement_mins (the value the
     SWITCH decision itself was based on), rounded once with Math.round. When
     the backend omits it, fall back to the departure/arrival datetime delta,
     rounded the same way. No other rounding path is used for arrival text. */

  const depDelta =
    alt && sel
      ? minutesBetween(sel.departure_datetime, alt.summary.departure_datetime)
      : null; /* > 0 => alternative leaves later */

  const arrivalFallback =
    alt && sel
      ? minutesBetween(alt.summary.arrival_datetime, sel.arrival_datetime)
      : null; /* > 0 => alternative arrives earlier */

  const gain: number | null = alt
    ? alt.arrival_improvement_mins !== null
      ? Math.round(alt.arrival_improvement_mins)
      : arrivalFallback
    : null;

  /* Canonical arrival clause shared by bullet and plain-language note. */
  const arrivalClause =
    gain === null
      ? null
      : gain <= 0
        ? "arrives at the same time"
        : `arrives ${gain} ${plural(gain)} earlier`;

  /* Sanitized backend ranking bullets, with any backend "Arrives ..." bullet
     replaced by the canonical figure so all surfaces agree exactly. */
  const sanitizedReasons: string[] = (alt?.ranking_reasons ?? [])
    .map(plainReason)
    .filter((r): r is string => r !== null)
    .filter((r) => !/^arrives\b/i.test(r));

  const plainAltReasons: string[] =
    gain !== null && gain > 0
      ? [`Arrives ${gain} ${plural(gain)} earlier.`, ...sanitizedReasons]
      : sanitizedReasons;

  let plainNote: string | null = null;
  if (alt && sel && (depDelta !== null || arrivalClause !== null)) {
    const depClause =
      depDelta === null
        ? null
        : depDelta === 0
          ? "your bus and the alternative depart at the same time"
          : `the alternative leaves ${Math.abs(depDelta)} ${plural(depDelta)} ${
              depDelta > 0 ? "later" : "earlier"
            } than your bus`;

    const body = depClause
      ? depClause + (arrivalClause ? ` and ${arrivalClause}` : "")
      : arrivalClause !== null
        ? `the alternative ${arrivalClause}`
        : "";

    plainNote =
      "In plain terms: " +
      body +
      (depDelta !== null && depDelta > 0 && gain !== null && gain > 0
        ? " — you wait a little longer at the stop, but you reach your destination sooner."
        : ".");
    if (!plainNote.endsWith(".")) plainNote += ".";
  }

  return (
    <section className="decision-section">
      <div
        className={
          "decision-card " + (actionClass[decision.action] ?? "action-insufficient")
        }
      >
        {/* ── 1. Verdict ── */}
        <div className="decision-head">
          <span className="decision-label">Step 3 · Recommendation</span>
          <div className="decision-verdict-row">
            <span className="decision-verdict-icon" aria-hidden="true">
              {actionEmoji[decision.action] ?? "⚪"}
            </span>
            <h2 className="decision-action">{decision.action}</h2>
          </div>
          <p className="decision-headline">
            {actionHeadline[decision.action] ?? decision.action}
          </p>
        </div>

        {/* ── 2. Journey at-a-glance ── */}
        {/*
          Three cases:
          A) sel + alt  → side-by-side compare (SWITCH)
          B) sel only   → single "Your current journey" summary (WAIT)
          C) neither    → unavailable message
        */}
        {(sel || alt) ? (
          alt ? (
            /* Case A: compare + plain-language note */
            <>
            <div className="journey-compare">
              {sel && (
                <div className="compare-col compare-selected">
                  <span className="compare-label">Your journey</span>
                  <p className="compare-route">{sel.route_details}</p>
                  <div className="compare-times">
                    <span className="compare-time-block">
                      <span className="compare-time-heading">Dep</span>
                      <strong>{formatTime(sel.departure_datetime)}</strong>
                    </span>
                    <span className="compare-arrow" aria-hidden="true">→</span>
                    <span className="compare-time-block">
                      <span className="compare-time-heading">Arr</span>
                      <strong>{formatTime(sel.arrival_datetime)}</strong>
                    </span>
                    {sel.journey_minutes !== null && (
                      <span className="compare-duration">
                        {Math.round(sel.journey_minutes)} min
                      </span>
                    )}
                  </div>
                </div>
              )}
              <div className="compare-col compare-alt">
                <span className="compare-label">
                  Alternative
                  {gain !== null && gain > 0 && (
                    <span className="compare-saving">
                      {" "}· {gain} min earlier
                    </span>
                  )}
                </span>
                <p className="compare-route">{alt.summary.route_details}</p>
                <div className="compare-times">
                  <span className="compare-time-block">
                    <span className="compare-time-heading">Dep</span>
                    <strong>{formatTime(alt.summary.departure_datetime)}</strong>
                  </span>
                  <span className="compare-arrow" aria-hidden="true">→</span>
                  <span className="compare-time-block">
                    <span className="compare-time-heading">Arr</span>
                    <strong>{formatTime(alt.summary.arrival_datetime)}</strong>
                  </span>
                  {alt.summary.journey_minutes !== null && (
                    <span className="compare-duration">
                      {Math.round(alt.summary.journey_minutes)} min
                    </span>
                  )}
                </div>
                {plainAltReasons.length > 0 && (
                  <ul className="ranking-reasons">
                    {plainAltReasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
            {plainNote && (
              <p className="compare-plainnote">{plainNote}</p>
            )}
            </>
          ) : sel ? (
            /* Case B: WAIT — single journey summary, full width */
            <div className="journey-summary-solo">
              <span className="compare-label">Your current journey</span>
              <p className="compare-route">{sel.route_details}</p>
              <div className="compare-times">
                <span className="compare-time-block">
                  <span className="compare-time-heading">Departs</span>
                  <strong>{formatTime(sel.departure_datetime)}</strong>
                </span>
                <span className="compare-arrow" aria-hidden="true">→</span>
                <span className="compare-time-block">
                  <span className="compare-time-heading">Arrives</span>
                  <strong>{formatTime(sel.arrival_datetime)}</strong>
                </span>
                {sel.journey_minutes !== null && (
                  <span className="compare-duration">
                    {Math.round(sel.journey_minutes)} min scheduled
                  </span>
                )}
              </div>
              {sel.transfer_stop && (
                <p className="journey-summary-transfer">
                  Transfer at <strong>{sel.transfer_stop}</strong>
                  {sel.transfer_wait_minutes !== null &&
                    ` · ${Math.round(sel.transfer_wait_minutes)} min wait`}
                </p>
              )}
            </div>
          ) : null
        ) : (
          /* Case C: no journey data at all */
          <p className="journey-summary-unavailable">
            Journey details unavailable — the recommendation is based on schedule data only.
          </p>
        )}

        {/* ── 3. Uncertainty callout ── */}
        {decision.uncertainty_note && (
          <div className="uncertainty-note">
            <span className="note-title">⚠ Arrival-time uncertainty</span>
            <p>{decision.uncertainty_note}</p>
          </div>
        )}

        <div className="decision-body">

          {/* ── 4. Reasons ── */}
          <div className="body-section">
            <h3 className="body-section-title">Why this recommendation</h3>
            <ul className="reason-list">
              {decision.reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </div>

          {/* ── 5. Weather ── */}
          <div className="body-section">
            <h3 className="body-section-title">Weather conditions</h3>
            {wx.available ? (
              <div className="weather-block">
                <p className={"risk-pill " + (riskTone[wx.risk_level ?? ""] ?? "")}>
                  {riskEmoji[wx.risk_level ?? ""] ?? "⚪"}{" "}
                  {wx.risk_level
                    ? `Environmental risk: ${wx.risk_level}`
                    : "Risk unknown"}
                </p>
                {wx.condition_summary && (
                  <p className="weather-summary">{wx.condition_summary}</p>
                )}
                {wx.risk_reasons.length > 0 && (
                  <ul className="weather-reasons">
                    {wx.risk_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                )}
                <p className="disclaimer-text">{wx.risk_disclaimer}</p>
              </div>
            ) : (
              <p className="weather-unavailable">
                Weather data unavailable — environmental conditions unknown.
              </p>
            )}
          </div>

          {/* ── 6. Community reports ── */}
          <div className="body-section">
            <h3 className="body-section-title">
              Community reports
              <span className="section-qualifier">unverified observations</span>
            </h3>
            {decision.community_reports.length > 0 ? (
              <>
                <ul className="report-list">
                  {decision.community_reports.map((r) => (
                    <li key={r.report_id} className="report-item">
                      <div className="report-top">
                        <span className="report-category">
                          {categoryLabels[r.category] ?? r.category}
                        </span>
                        <span className="report-age">
                          {timeAgo(r.created_at)}
                        </span>
                      </div>
                      <p className="report-desc">{r.description}</p>
                      <p className="report-meta mono">
                        {r.route_id ? `route ${r.route_id}` : null}
                        {r.route_id && r.stop_id ? " · " : null}
                        {r.stop_id ? `stop ${r.stop_id}` : null}
                      </p>
                    </li>
                  ))}
                </ul>
                <p className="disclaimer-text">
                  Unverified community observations — they do not confirm a
                  service disruption.
                </p>
              </>
            ) : (
              <p className="weather-unavailable">
                No active community reports for your origin stop.
              </p>
            )}
          </div>

        </div>

        {/* ── 7. Data limitations (collapsed) ── */}
        <details className="limitations">
          <summary>Data limitations</summary>
          <ul>
            {decision.data_limitations.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </details>
      </div>
    </section>
  );
}
