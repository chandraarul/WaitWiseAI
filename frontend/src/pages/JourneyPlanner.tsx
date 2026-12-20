import { useState } from "react";
import { useNavigate } from "react-router-dom";
import StopSearchField from "../components/StopSearchField";
import JourneyList from "../components/JourneyList";
import { evaluateDecision, searchJourneys, ApiError } from "../api/client";
import type { DecisionResponse, JourneyOption, StopResult } from "../api/types";

type Phase =
  | { kind: "idle" }
  | { kind: "searching" }
  | { kind: "search-error"; message: string }
  | { kind: "results"; journeys: JourneyOption[]; dataNote: string }
  | { kind: "no-journeys" }
  | { kind: "decision-error"; message: string };

export default function JourneyPlanner() {
  const navigate = useNavigate();
  const [origin, setOrigin] = useState<StopResult | null>(null);
  const [destination, setDestination] = useState<StopResult | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [deciding, setDeciding] = useState(false);

  const readyForSearch =
    origin !== null &&
    destination !== null &&
    origin.stop_id !== destination.stop_id;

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
        setPhase({ kind: "results", journeys: resp.journeys, dataNote: resp.data_note });
      }
    } catch (err) {
      setPhase({
        kind: "search-error",
        message: err instanceof ApiError ? err.detail : "Journey search failed unexpectedly.",
      });
    }
  }

  async function handleDecide() {
    if (!origin || !destination || selectedIndex === null) return;
    setDeciding(true);
    try {
      const resp: DecisionResponse = await evaluateDecision({
        origin_id: origin.stop_id,
        destination_id: destination.stop_id,
        selected_index: selectedIndex,
      });
      navigate("/decision", { state: { decision: resp } });
    } catch (err) {
      setPhase({
        kind: "decision-error",
        message: err instanceof ApiError ? err.detail : "Decision evaluation failed unexpectedly.",
      });
    } finally {
      setDeciding(false);
    }
  }

  return (
    <div className="page-layout">
      <div className="page-header">
        <h1 className="page-title">Plan your journey</h1>
        <p className="page-subtitle">
          Enter where you're travelling from and to. We'll find your options and
          help you decide whether to wait or switch buses.
        </p>
      </div>

      {/* Search panel */}
      <section className="panel search-panel">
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
          {phase.kind === "searching" ? "Searching…" : "Find journeys"}
        </button>
      </section>

      {/* Error states */}
      {phase.kind === "search-error" && (
        <section className="panel error-panel" role="alert">
          <h2>Search failed</h2>
          <p>{phase.message}</p>
          <p className="hint">Check the backend is running and try again.</p>
        </section>
      )}

      {phase.kind === "decision-error" && (
        <section className="panel error-panel" role="alert">
          <h2>Could not get a recommendation</h2>
          <p>{phase.message}</p>
        </section>
      )}

      {phase.kind === "no-journeys" && (
        <section className="panel empty-panel">
          <h2>No journeys found</h2>
          <p>
            There are no scheduled direct or one-change journeys between these
            stops for the current service window.
          </p>
        </section>
      )}

      {/* Results + decide */}
      {phase.kind === "results" && (
        <JourneyList
          journeys={phase.journeys}
          selectedIndex={selectedIndex}
          onSelect={setSelectedIndex}
          dataNote={phase.dataNote}
          deciding={deciding}
          onDecide={handleDecide}
        />
      )}
    </div>
  );
}
