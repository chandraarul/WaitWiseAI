import { BrowserRouter, Routes, Route } from "react-router-dom";
import Nav from "./components/Nav";
import Landing from "./pages/Landing";
import JourneyPlanner from "./pages/JourneyPlanner";
import DecisionResults from "./pages/DecisionResults";
import CommunityPage from "./pages/CommunityPage";
import HowItWorks from "./pages/HowItWorks";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Landing has its own full-screen layout — no Nav */}
        <Route path="/" element={<Landing />} />

        {/* Inner pages share the persistent Nav */}
        <Route
          path="/*"
          element={
            <>
              <Nav />
              <main>
                <Routes>
                  <Route path="plan"          element={<JourneyPlanner />} />
                  <Route path="decision"      element={<DecisionResults />} />
                  <Route path="reports"       element={<CommunityPage />} />
                  <Route path="how-it-works"  element={<HowItWorks />} />
                  <Route path="*"             element={<JourneyPlanner />} />
                </Routes>
              </main>
              <footer className="app-footer inner-footer">
                <p>
                  All journey times are scheduled GTFS estimates — not live bus
                  positions or actual delays. Community reports are unverified
                  observations. TrustScore is a heuristic signal, not a calibrated
                  probability.
                </p>
              </footer>
            </>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}
