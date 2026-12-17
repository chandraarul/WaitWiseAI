from datetime import datetime

import pandas as pd


# --------------------------------------------------
# SCHEDULED STATUS VALUES
# --------------------------------------------------

STATUS_UPCOMING   = "upcoming"    # departure is in the future
STATUS_DEPARTED   = "departed"    # departed but not yet arrived
STATUS_COMPLETED  = "completed"   # arrival time has passed
STATUS_UNKNOWN    = "unknown"     # datetime data missing or invalid


# --------------------------------------------------
# ETA ENRICHMENT
# --------------------------------------------------

def enrich_with_eta(
    journey_results: pd.DataFrame,
    current_datetime: datetime = None
) -> pd.DataFrame:
    """
    Enrich a journey results DataFrame from journey_service.search_journeys()
    with scheduled-time countdowns and status flags.

    Parameters
    ----------
    journey_results : pd.DataFrame
        DataFrame returned by search_journeys().  Expected columns:
            departure_datetime  – naive Python datetime
            arrival_datetime    – naive Python datetime
        All other columns are carried through unchanged.

    current_datetime : datetime, optional
        Reference time for calculations.  Defaults to datetime.now().
        Pass a fixed value in tests for reproducible results.

    Returns
    -------
    pd.DataFrame
        A copy of the input with these additional columns appended:

        eta_reference_time      datetime  – the reference time used
        mins_to_departure       float     – minutes until scheduled
                                            departure (negative when past)
        mins_to_arrival         float     – minutes until scheduled
                                            arrival (negative when past)
        departure_passed        bool      – True when departure is in the past
        arrival_passed          bool      – True when arrival is in the past
        is_feasible             bool      – True when departure has not yet
                                            passed (commuter can still board)
        scheduled_status        str       – "upcoming" / "departed" /
                                            "completed" / "unknown"

    Notes
    -----
    These calculations are based solely on scheduled GTFS timetable data.
    They do not reflect live bus positions, actual delays, or real-time
    traffic conditions.  Treat all values as scheduled estimates only.
    """

    if current_datetime is None:
        current_datetime = datetime.now()

    # Return an empty enriched frame without crashing.
    if journey_results is None or journey_results.empty:
        empty = pd.DataFrame(columns=list(journey_results.columns) + [
            "eta_reference_time",
            "mins_to_departure",
            "mins_to_arrival",
            "departure_passed",
            "arrival_passed",
            "is_feasible",
            "scheduled_status"
        ])
        return empty

    enriched = journey_results.copy()

    enriched["eta_reference_time"] = current_datetime

    # ---- per-row calculations ----------------------------------------

    def _minutes_until(dt_value):
        """Return float minutes from now until dt_value.
        Negative means the time has already passed.
        Returns None if dt_value is not a usable datetime."""
        if not isinstance(dt_value, datetime):
            try:
                dt_value = pd.Timestamp(dt_value).to_pydatetime()
            except Exception:
                return None
        try:
            return (dt_value - current_datetime).total_seconds() / 60.0
        except Exception:
            return None

    dep_col = enriched["departure_datetime"]
    arr_col = enriched["arrival_datetime"]

    enriched["mins_to_departure"] = dep_col.apply(_minutes_until)
    enriched["mins_to_arrival"]   = arr_col.apply(_minutes_until)

    # Boolean flags – treat None as False for safety.
    enriched["departure_passed"] = enriched["mins_to_departure"].apply(
        lambda m: False if m is None else m < 0.0
    )

    enriched["arrival_passed"] = enriched["mins_to_arrival"].apply(
        lambda m: False if m is None else m < 0.0
    )

    # A journey is feasible when the commuter can still board
    # (scheduled departure has not yet passed).
    enriched["is_feasible"] = ~enriched["departure_passed"]

    # ---- status label ------------------------------------------------

    def _status(row):
        mtd = row["mins_to_departure"]
        mta = row["mins_to_arrival"]

        if mtd is None or mta is None:
            return STATUS_UNKNOWN

        if mtd > 0.0:
            return STATUS_UPCOMING     # departure is still ahead

        if mta > 0.0:
            return STATUS_DEPARTED     # past departure, before arrival

        return STATUS_COMPLETED        # past arrival

    enriched["scheduled_status"] = enriched.apply(_status, axis=1)

    return enriched


# --------------------------------------------------
# DISPLAY HELPER
# --------------------------------------------------

def display_eta(enriched: pd.DataFrame) -> None:
    """
    Print a human-readable summary of an enriched journey DataFrame.
    Intended for CLI use and manual inspection.
    """

    if enriched is None or enriched.empty:
        print("No journey results to display.")
        return

    ref = enriched.iloc[0]["eta_reference_time"]
    print(f"\nReference time : {ref.strftime('%d-%m-%Y %H:%M:%S')}")
    print(f"Journeys shown : {len(enriched)}")
    print("Note: All times are scheduled estimates from GTFS timetable data.")
    print("      They do not reflect live bus positions or actual delays.")

    for number, (_, row) in enumerate(enriched.iterrows(), 1):

        print(f"\nOption {number}  [{row['scheduled_status'].upper()}]")
        print("  Routes      :", row["route_details"])
        print("  Type        :", row["journey_type"])

        dep = row["departure_datetime"]
        arr = row["arrival_datetime"]

        dep_str = dep.strftime("%d-%m-%Y %H:%M") if isinstance(dep, datetime) else str(dep)
        arr_str = arr.strftime("%d-%m-%Y %H:%M") if isinstance(arr, datetime) else str(arr)

        print(f"  Departure   : {dep_str}")
        print(f"  Arrival     : {arr_str}")

        mtd = row["mins_to_departure"]
        mta = row["mins_to_arrival"]

        if mtd is not None:
            if mtd >= 0:
                print(f"  Departs in  : {round(mtd, 1)} min (scheduled)")
            else:
                print(f"  Departed    : {round(abs(mtd), 1)} min ago (scheduled)")

        if mta is not None:
            if mta >= 0:
                print(f"  Arrives in  : {round(mta, 1)} min (scheduled)")
            else:
                print(f"  Arrived     : {round(abs(mta), 1)} min ago (scheduled)")

        print(f"  Feasible    : {row['is_feasible']}")
        print(f"  Duration    : {round(row['journey_minutes'], 1)} min")

        if row["journey_type"] == "one_transfer":
            print(f"  Transfer at : {row['transfer_stop']}")
            print(f"  Transfer wait: {round(row['transfer_wait_minutes'], 1)} min")
