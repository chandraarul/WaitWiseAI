import { useState } from "react";
import StopSearchField from "./components/StopSearchField";
import JourneyList from "./components/JourneyList";
import DecisionCard from "./components/DecisionCard";
import CommunityReports from "./components/CommunityReports";
import {
  evaluateDecision,
  searchJourneys,
  ApiError,
} from "./api/client";
import type {
  DecisionResponse,
  JourneyOption,
  StopResult,
} from "./api/types";

type Phase =
  | { kind: "idle" }
  | { kind: "searching" }
  | { kind: "search-error"; message: string }
  | { kind: "results"; journeys: JourneyOption[]; dataNote: string }
  | { kind: "no-journeys" }
  | { kind: "decision-error"; message: string }
  | { kind: "decision"; decision: DecisionResponse };

export default function App() {
  const [origin, setOrigin] = useState<StopResult | null>(null);
  const [destination, setDestination] = useState<StopResult | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [deciding, setDeciding] = useState(false);

  const readyForSearch =
    origin !== null && destination !== null && origin.stop_id !== destination.stop_id;

  async function handleSearch() {
    if (!origin || !destination) return;
    setSelectedIndex(null);
    setPhase({ kind: "searching" });
    try {
      const resp = await searchJourneys({
        origin_id: origin.stop_id,
        destination_id: destination.stop_id,
        max_results: 10,
      });
      if (resp.journeys.length === 0) {
        setPhase({ kind: "no-journeys" });
      } else {
        setPhase({
          kind: "results",
          journeys: resp.journeys,
          dataNote: resp.data_note,
        });
      }
    } catch (err) {
      setPhase({
        kind: "search-error",
        message:
          err instanceof ApiError
            ? err.detail
            : "Journey search failed unexpectedly.",
      });
    }
  }

  async function handleDecide() {
    if (!origin || !destination || selectedIndex === null) return;
    setDeciding(true);
    try {
      const resp = await evaluateDecision({
        origin_id: origin.stop_id,
        destination_id: destination.stop_id,
        selected_index: selectedIndex,
      });
      setPhase({ kind: "decision", decision: resp });
    } catch (err) {
      setPhase({
        kind: "decision-error",
        message:
          err instanceof ApiError
            ? err.detail
            : "Decision evaluation failed unexpectedly.",
      });
    } finally {
      setDeciding(false);
    }
  }

  /* Step indicator: which of the three workflow steps is active/done */
  const stepSearch =
    phase.kind === "idle" || phase.kind === "searching" || phase.kind === "search-error"
      ? "active"
      : "done";
  const stepPick =
    phase.kind === "results"
      ? selectedIndex === null
        ? "active"
        : "done"
      : phase.kind === "decision" || phase.kind === "decision-error"
      ? "done"
      : "pending";
  const stepDecide =
    phase.kind === "decision"
      ? "done"
      : phase.kind === "decision-error"
      ? "active"
      : deciding
      ? "active"
      : "pending";

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">W</div>
          <div>
            <h1>WaitWise AI</h1>
            <p className="brand-tagline">Winter commute companion · Delhi-NCR</p>
          </div>
        </div>
        <p className="header-note">
          Schedule-based planning with decision support under uncertainty.
        </p>
      </header>

      {/* Workflow steps */}
      <nav className="steps-bar" aria-label="Workflow steps">
        <div className={`step step-${stepSearch}`}>
          <span className="step-num">1</span>
          <span className="step-label">Plan</span>
        </div>
        <div className="step-connector" />
        <div className={`step step-${stepPick}`}>
          <span className="step-num">2</span>
          <span className="step-label">Pick</span>
        </div>
        <div className="step-connector" />
        <div className={`step step-${stepDecide}`}>
          <span className="step-num">3</span>
          <span className="step-label">Decide</span>
        </div>
      </nav>

      <main className="app-main">
        {/* ── Step 1: Plan ── */}
        <section className="panel search-panel">
          <h2 className="panel-title">Plan your journey</h2>
          <div className="stop-grid">
            <StopSearchField
              label="From"
              value={origin}
              onChange={setOrigin}
              placeholder="Origin stop name…"
            />
            <StopSearchField
              label="To"
              value={destination}
              onChange={setDestination}
              placeholder="Destination stop name…"
            />
          </div>

          {origin && destination && origin.stop_id === destination.stop_id && (
            <p className="field-error">
              Origin and destination must be different stops.
            </p>
          )}

          <button
            type="button"
            className="primary-action"
            disabled={!readyForSearch || phase.kind === "searching"}
            onClick={handleSearch}
          >
            {phase.kind === "searching" ? "Searching…" : "Search journeys"}
          </button>
        </section>

        {phase.kind === "search-error" && (
          <section className="panel error-panel" role="alert">
            <h2>Journey search failed</h2>
            <p>{phase.message}</p>
            <p className="hint">
              This is a request error — it does not mean no journeys exist.
              Confirm the backend is running and try again.
            </p>
          </section>
        )}

        {phase.kind === "no-journeys" && (
          <section className="panel empty-panel">
            <h2>No scheduled journeys found</h2>
            <p>
              The GTFS schedule contains no direct or one-transfer journeys
              between these stops for the current service window.
            </p>
          </section>
        )}

        {/* ── Step 2: Pick + Step 3 trigger ── */}
        {phase.kind === "results" && (
          <JourneyList
            journeys={phase.journeys}
            selectedIndex={selectedIndex}
            onSelect={(i) => setSelectedIndex(i)}
            dataNote={phase.dataNote}
            deciding={deciding}
            onDecide={handleDecide}
          />
        )}

        {phase.kind === "decision-error" && (
          <section className="panel error-panel" role="alert">
            <h2>Decision evaluation failed</h2>
            <p>{phase.message}</p>
          </section>
        )}

        {/* ── Step 3: Recommendation ── */}
        {phase.kind === "decision" && (
          <DecisionCard decision={phase.decision} />
        )}

        <CommunityReports />
      </main>

      <footer className="app-footer">
        <p>
          All journey times are scheduled GTFS estimates — not live bus
          positions or actual delays. Community reports are unverified
          observations. TrustScore is a heuristic signal, not a calibrated
          probability.
        </p>
      </footer>
    </div>
  );
}
