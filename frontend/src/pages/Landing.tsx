import { Link } from "react-router-dom";

const FEATURES = [
  {
    icon: "🗓️",
    title: "Delhi bus schedule",
    body: "Journeys are based on the official GTFS timetable from DTC and DIMTS.",
  },
  {
    icon: "🌤️",
    title: "Live weather risk",
    body: "Real-time fog, wind and visibility data from Open-Meteo, updated every request.",
  },
  {
    icon: "👥",
    title: "Commuter reports",
    body: "Anonymous observations from other travellers at your stop, right now.",
  },
];

export default function Landing() {
  return (
    <div className="landing">
      {/* Hero */}
      <section className="landing-hero">
        <div className="landing-hero-inner">
          <div className="landing-brand-pill">
            <span className="landing-brand-mark" aria-hidden="true">W</span>
            <span>WaitWise AI</span>
          </div>
          <h1 className="landing-headline">
            Should I wait for my bus<br />or take a different one?
          </h1>
          <p className="landing-subheadline">
            In Delhi winters, fog and traffic can make buses late without warning.
            WaitWise AI checks your schedule, the weather and reports from fellow
            commuters — then gives you a clear <strong>WAIT</strong> or{" "}
            <strong>SWITCH</strong> recommendation.
          </p>
          <div className="landing-cta-row">
            <Link to="/plan" className="landing-cta-btn">
              Plan my journey →
            </Link>
            <Link to="/how-it-works" className="landing-cta-secondary">
              How does it work?
            </Link>
          </div>
          <p className="landing-disclaimer">
            Based on scheduled GTFS data · Not live bus tracking
          </p>
        </div>
      </section>

      {/* Feature cards */}
      <section className="landing-features" aria-label="What WaitWise AI uses">
        <div className="landing-features-inner">
          <h2 className="landing-features-title">
            Three signals. One clear answer.
          </h2>
          <div className="landing-card-grid">
            {FEATURES.map(({ icon, title, body }) => (
              <div key={title} className="landing-card">
                <span className="landing-card-icon" aria-hidden="true">
                  {icon}
                </span>
                <h3 className="landing-card-title">{title}</h3>
                <p className="landing-card-body">{body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Bottom CTA strip */}
      <section className="landing-bottom-cta">
        <p className="landing-bottom-text">
          Ready to make a smarter commute decision?
        </p>
        <Link to="/plan" className="landing-cta-btn">
          Plan my journey →
        </Link>
      </section>
    </div>
  );
}
