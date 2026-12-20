import { useLocation, Link } from "react-router-dom";
import DecisionCard from "../components/DecisionCard";
import type { DecisionResponse } from "../api/types";

export default function DecisionResults() {
  const location = useLocation();
  const decision = (location.state as { decision?: DecisionResponse } | null)
    ?.decision ?? null;

  if (!decision) {
    return (
      <div className="page-layout">
        <div className="page-header">
          <h1 className="page-title">Recommendation</h1>
        </div>
        <section className="panel empty-panel">
          <h2>No recommendation to show</h2>
          <p>Go back and select a journey first.</p>
          <Link to="/plan" className="primary-action" style={{ display: "inline-block", marginTop: "12px" }}>
            ← Back to Journey Planner
          </Link>
        </section>
      </div>
    );
  }

  return (
    <div className="page-layout">
      <div className="page-header-row">
        <Link to="/plan" className="back-link back-link-prominent">← Back to planner</Link>
      </div>
      <DecisionCard decision={decision} />
      <div className="decide-cta decision-search-again">
        <Link to="/plan" className="primary-action">
          Search again
        </Link>
      </div>
    </div>
  );
}
