import { useEffect, useRef, useState } from "react";
import type { StopResult } from "../api/types";
import { searchStops, getStopsNearby, ApiError } from "../api/client";

interface StopSearchFieldProps {
  label: string;
  value: StopResult | null;
  onChange: (stop: StopResult | null) => void;
  placeholder?: string;
}

/**
 * One origin/destination selector.
 *
 * Provides two ways to pick a stop:
 *   1. Debounced name search (GET /stops/search) — always available.
 *   2. "Find nearby" button — requests browser geolocation on explicit click,
 *      then fetches GET /stops/nearby.  Never acquires location silently.
 *
 * Both paths surface the same suggestion list and call onChange(stop).
 */
export default function StopSearchField({
  label,
  value,
  onChange,
  placeholder = "Type a stop name…",
}: StopSearchFieldProps) {
  const [query, setQuery] = useState("");
  const [suggestions, setSuggestions] = useState<StopResult[]>([]);
  // Maps stop_id → distance label shown in the suggestion row when
  // suggestions came from the nearby endpoint.  Empty for name-search results.
  const [nearbyHints, setNearbyHints] = useState<Record<string, string>>({});
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nearbyLoading, setNearbyLoading] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  // Close the suggestion list on outside click.
  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  // Debounced name search — clears any nearby hints when user starts typing.
  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length === 0) {
      setSuggestions([]);
      setNearbyHints({});
      setError(null);
      setOpen(false);
      return;
    }

    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoading(true);
      setError(null);
      setNearbyHints({});
      try {
        const resp = await searchStops(trimmed, 8);
        if (!cancelled) {
          setSuggestions(resp.stops);
          setOpen(true);
        }
      } catch (err) {
        if (!cancelled) {
          setSuggestions([]);
          setOpen(false);
          setError(
            err instanceof ApiError
              ? err.detail
              : "Stop search failed unexpectedly."
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 280);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query]);

  function select(stop: StopResult) {
    onChange(stop);
    setQuery(stop.stop_name);
    setOpen(false);
  }

  function clear() {
    onChange(null);
    setQuery("");
    setSuggestions([]);
    setNearbyHints({});
    setOpen(false);
    setError(null);
  }

  // ---- Find nearby stops ----------------------------------------------------
  // Called only on explicit button press.  Acquires geolocation then fetches
  // the backend.  Distance values come directly from the API; no calculation
  // is performed in the frontend.

  function handleFindNearby() {
    if (!("geolocation" in navigator)) {
      setError("Your browser does not support geolocation.");
      return;
    }

    setNearbyLoading(true);
    setError(null);
    setSuggestions([]);
    setNearbyHints({});
    setOpen(false);

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const { latitude, longitude } = pos.coords;
        try {
          const resp = await getStopsNearby(latitude, longitude, 2.0, 8);
          if (resp.stops.length === 0) {
            setError("No GTFS stops found within 2 km of your location.");
          } else {
            const hints: Record<string, string> = {};
            resp.stops.forEach((s) => {
              hints[s.stop_id] = `${s.distance_km.toFixed(2)} km`;
            });
            setNearbyHints(hints);
            // NearbyStopResult is a superset of StopResult — cast is safe.
            setSuggestions(resp.stops as StopResult[]);
            setOpen(true);
          }
        } catch (err) {
          setError(
            err instanceof ApiError
              ? err.detail
              : "Could not load nearby stops."
          );
        } finally {
          setNearbyLoading(false);
        }
      },
      (geoErr) => {
        setNearbyLoading(false);
        if (geoErr.code === geoErr.PERMISSION_DENIED) {
          setError(
            "Location access was denied. Type a stop name to search manually."
          );
        } else if (geoErr.code === geoErr.POSITION_UNAVAILABLE) {
          setError("Your location is currently unavailable.");
        } else {
          setError("Location request timed out. Try searching by name.");
        }
      },
      { timeout: 10000, maximumAge: 60000 }
    );
  }

  return (
    <div className="stop-field" ref={boxRef}>
      <label className="field-label">{label}</label>

      <div className="stop-input-row">
        <input
          className="stop-input"
          value={query}
          placeholder={placeholder}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => suggestions.length > 0 && setOpen(true)}
          aria-label={label}
        />
        {value ? (
          <button
            type="button"
            className="ghost-button"
            onClick={clear}
            aria-label={`Clear ${label}`}
          >
            Clear
          </button>
        ) : (
          <button
            type="button"
            className="ghost-button nearby-btn"
            onClick={handleFindNearby}
            disabled={nearbyLoading}
            aria-label="Find stops near your location"
            title="Find stops near your current location"
          >
            {nearbyLoading ? "Locating…" : "Near me"}
          </button>
        )}
      </div>

      {/* Loading indicators */}
      {loading && <p className="field-hint">Searching stops…</p>}
      {nearbyLoading && (
        <p className="field-hint">Finding stops near your location…</p>
      )}

      {/* Error */}
      {error && <p className="field-error">{error}</p>}

      {/* Confirmed selection */}
      {value && !loading && !error && (
        <p className="field-hint selected">
          Selected: <strong>{value.stop_name}</strong>{" "}
          <span className="mono">({value.stop_id})</span>
        </p>
      )}

      {/* Empty name-search result */}
      {open && suggestions.length === 0 && !loading && !error && (
        <p className="field-hint">No matching stops.</p>
      )}

      {/* Suggestion list — shared by both name search and nearby */}
      {open && suggestions.length > 0 && (
        <>
          {Object.keys(nearbyHints).length > 0 && (
            <p className="nearby-note">
              Straight-line estimates · not walking distances
            </p>
          )}
          <ul className="suggestion-list" role="listbox">
            {suggestions.map((s) => (
              <li
                key={s.stop_id}
                role="option"
                aria-selected={value?.stop_id === s.stop_id}
              >
                <button
                  type="button"
                  className={
                    "suggestion-item" +
                    (value?.stop_id === s.stop_id ? " selected" : "")
                  }
                  onClick={() => select(s)}
                >
                  <span className="stop-name">{s.stop_name}</span>
                  <span className="mono stop-id-chip">
                    {nearbyHints[s.stop_id]
                      ? nearbyHints[s.stop_id]
                      : s.stop_id}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
