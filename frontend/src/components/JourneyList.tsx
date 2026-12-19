import type { JourneyOption } from "../api/types";

interface JourneyListProps {
  journeys: JourneyOption[];
  selectedIndex: number | null;
  onSelect: (index: number) => void;
  dataNote: string;
  /** Whether the decision call is in-flight */
  deciding: boolean;
  /** Fire the WAIT/SWITCH evaluation */
  onDecide: () => void;
}

function formatTime(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatCountdown(mins: number | null): string {
  if (mins === null) return "—";
  if (mins < 0) return `${Math.abs(Math.round(mins))} min ago`;
  return `in ${Math.round(mins)} min`;
}

const statusLabels: Record<string, string> = {
  upcoming: "Upcoming",
  departed: "Departed",
  completed: "Completed",
  unknown: "Unknown",
};

/**
 * Schedule-based journey options returned by POST /journeys/search.
 * Only feasible options (departure not yet passed) are selectable.
 * The WAIT/SWITCH trigger button lives here so Pick and Decide feel like one step.
 */
export default function JourneyList({
  journeys,
  selectedIndex,
  onSelect,
  dataNote,
  deciding,
  onDecide,
}: JourneyListProps) {
  return (
    <section className="journey-section">
      <div className="section-header">
        <h2>Journey options</h2>
        <span className="schedule-badge">Schedule-based · GTFS</span>
      </div>
      <p className="section-note">{dataNote}</p>

      <ul className="journey-list">
        {journeys.map((j, i) => {
          const selectable = j.is_feasible;
          const isSelected = selectedIndex === i;
          return (
            <li key={`${j.first_trip_id}-${j.second_trip_id ?? "x"}-${i}`}>
              <button
                type="button"
                className={
                  "journey-card" +
                  (isSelected ? " selected" : "") +
                  (selectable ? "" : " disabled")
                }
                disabled={!selectable}
                onClick={() => onSelect(i)}
                aria-pressed={isSelected}
              >
                <div className="journey-top-row">
                  <span className={"type-badge type-" + j.journey_type}>
                    {j.journey_type === "direct" ? "Direct" : "One transfer"}
                  </span>
                  <span className={"status status-" + j.scheduled_status}>
                    {statusLabels[j.scheduled_status] ?? j.scheduled_status}
                  </span>
                </div>

                <div className="journey-route">{j.route_details}</div>

                {j.journey_type === "one_transfer" && (
                  <div className="transfer-row">
                    Transfer at <strong>{j.transfer_stop}</strong> · wait{" "}
                    {Math.round(j.transfer_wait_minutes)} min
                  </div>
                )}

                <div className="journey-times">
                  <div className="time-block">
                    <span className="time-label">Departs</span>
                    <span className="time-value">
                      {formatTime(j.departure_datetime)}
                    </span>
                    <span className={
                      "time-sub" +
                      (j.mins_to_departure !== null && j.mins_to_departure >= 0 && j.mins_to_departure <= 10
                        ? " time-urgent"
                        : "")
                    }>
                      {formatCountdown(j.mins_to_departure)}
                    </span>
                  </div>
                  <div className="time-block">
                    <span className="time-label">Arrives</span>
                    <span className="time-value">
                      {formatTime(j.arrival_datetime)}
                    </span>
                    <span className="time-sub">
                      {formatCountdown(j.mins_to_arrival)}
                    </span>
                  </div>
                  <div className="time-block">
                    <span className="time-label">Duration</span>
                    <span className="time-value">
                      {Math.round(j.journey_minutes)} min
                    </span>
                    <span className="time-sub">scheduled</span>
                  </div>
                </div>

                {!selectable && (
                  <p className="not-selectable">
                    Departure has passed — cannot be boarded.
                  </p>
                )}
              </button>
            </li>
          );
        })}
      </ul>

      {/* Decide CTA — attached below the list so Pick + Decide feel like one step */}
      <div className="decide-cta">
        {selectedIndex === null ? (
          <p className="decide-hint">Select a journey above to get a recommendation.</p>
        ) : (
          <button
            type="button"
            className="primary-action accent decide-btn"
            disabled={deciding}
            onClick={onDecide}
          >
            {deciding ? "Evaluating…" : "Should I wait or switch? →"}
          </button>
        )}
      </div>
    </section>
  );
}
