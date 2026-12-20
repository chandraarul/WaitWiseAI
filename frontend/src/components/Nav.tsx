import { useState } from "react";
import { NavLink, Link } from "react-router-dom";

const LINKS = [
  { to: "/plan",          label: "Plan Journey" },
  { to: "/reports",       label: "Reports"      },
  { to: "/how-it-works",  label: "How it works" },
];

export default function Nav() {
  const [open, setOpen] = useState(false);

  return (
    <header className="site-nav">
      <div className="site-nav-inner">
        <Link to="/" className="nav-brand" onClick={() => setOpen(false)}>
          <span className="nav-brand-mark" aria-hidden="true">W</span>
          <span className="nav-brand-name">WaitWise AI</span>
        </Link>

        {/* Desktop links */}
        <nav className="nav-links" aria-label="Main navigation">
          {LINKS.map(({ to, label }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                "nav-link" + (isActive ? " nav-link-active" : "")
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>

        {/* Mobile hamburger */}
        <button
          className="nav-hamburger"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <span className={`hamburger-icon${open ? " open" : ""}`} />
        </button>
      </div>

      {/* Mobile drawer */}
      {open && (
        <nav className="nav-drawer" aria-label="Mobile navigation">
          {LINKS.map(({ to, label }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                "drawer-link" + (isActive ? " drawer-link-active" : "")
              }
              onClick={() => setOpen(false)}
            >
              {label}
            </NavLink>
          ))}
        </nav>
      )}
    </header>
  );
}
