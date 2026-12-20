import { Link } from "react-router-dom";

export default function HowItWorks() {
  return (
    <div className="page-layout">
      <div className="page-header">
        <h1 className="page-title">How WaitWise AI works</h1>
        <p className="page-subtitle">
          WaitWise AI helps you decide in seconds — using real data, not guesswork.
        </p>
      </div>

      <section className="hiw-section panel">
        <h2 className="hiw-heading">What it does</h2>
        <p>
          WaitWise AI looks up the official Delhi bus schedule (GTFS data from DTC and DIMTS),
          checks today's weather conditions, and reads recent reports from commuters at your
          stop. It then gives you a single recommendation: <strong>WAIT</strong> or{" "}
          <strong>SWITCH</strong>.
        </p>
        <p>
          It does <strong>not</strong> use live bus-tracking or GPS. All journey times are
          scheduled estimates. If a bus is running late, the app cannot know that unless a
          commuter has reported it.
        </p>
      </section>

      <section className="hiw-section panel">
        <h2 className="hiw-heading">What the recommendations mean</h2>
        <div className="hiw-verdict-grid">
          <div className="hiw-verdict hiw-wait">
            <span className="hiw-verdict-icon">🟢</span>
            <div>
              <strong>WAIT</strong>
              <p>
                Stay at your stop. Your selected bus is the best option
                based on the schedule. No meaningfully earlier alternative
                was found.
              </p>
            </div>
          </div>
          <div className="hiw-verdict hiw-switch">
            <span className="hiw-verdict-icon">🟡</span>
            <div>
              <strong>SWITCH</strong>
              <p>
                There is another bus that arrives at least 10 minutes earlier
                than your selected one and is still boardable. Consider taking
                it instead.
              </p>
            </div>
          </div>
          <div className="hiw-verdict hiw-insufficient">
            <span className="hiw-verdict-icon">⚪</span>
            <div>
              <strong>Not enough information</strong>
              <p>
                The app cannot make a confident recommendation — usually because
                the scheduled departure has already passed and there is no live
                data to confirm whether the bus ran. Check on-site signage or
                ask fellow commuters.
              </p>
            </div>
          </div>
        </div>
      </section>

      <section className="hiw-section panel">
        <h2 className="hiw-heading">Data sources</h2>
        <table className="hiw-table">
          <thead>
            <tr><th>Source</th><th>What it provides</th><th>What it cannot tell you</th></tr>
          </thead>
          <tbody>
            <tr>
              <td data-label="Source">Delhi GTFS (DTC / DIMTS)</td>
              <td data-label="What it provides">Scheduled departure and arrival times, routes, stops</td>
              <td data-label="What it cannot tell you">Whether a bus is actually running on time right now</td>
            </tr>
            <tr>
              <td data-label="Source">Open-Meteo</td>
              <td data-label="What it provides">Temperature, visibility, wind speed, relative humidity</td>
              <td data-label="What it cannot tell you">Whether bad weather has caused a specific bus to be delayed</td>
            </tr>
            <tr>
              <td data-label="Source">Community reports</td>
              <td data-label="What it provides">Unverified observations from commuters at stops</td>
              <td data-label="What it cannot tell you">Confirmed facts — a single report does not prove a disruption</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="hiw-section panel">
        <h2 className="hiw-heading">Honest limitations</h2>
        <ul className="hiw-list">
          <li>No live vehicle positions or real-time delay data are used.</li>
          <li>Weather risk means conditions are adverse — not that your bus is late.</li>
          <li>Community reports are anonymous and unverified by WaitWise AI.</li>
          <li>TrustScore is a heuristic signal, not a calibrated probability.</li>
          <li>Journey times come from the static GTFS schedule, which may not reflect cancellations or service changes.</li>
        </ul>
      </section>

      <div className="hiw-cta">
        <Link to="/plan" className="primary-action" style={{ display: "inline-block" }}>
          Plan my journey →
        </Link>
      </div>
    </div>
  );
}
