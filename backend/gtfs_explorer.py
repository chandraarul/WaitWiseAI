
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd


# --------------------------------------------------
# 1. DATASET CONFIGURATION
# --------------------------------------------------

DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
    / "Version1"
)

TIMEZONE = ZoneInfo("Asia/Kolkata")


# --------------------------------------------------
# 2. LOAD SMALL GTFS FILES
# --------------------------------------------------

def load_gtfs(filename):
    path = DATA_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing GTFS file: {filename}")

    return pd.read_csv(
        path,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig"
    )


# --------------------------------------------------
# 3. CHECK WHICH SERVICES OPERATE TODAY
# --------------------------------------------------

def get_active_services(today):

    calendar = load_gtfs("calendar.txt")

    weekday = today.strftime("%A").lower()

    start_dates = pd.to_datetime(
        calendar["start_date"],
        format="%Y%m%d",
        errors="coerce"
    ).dt.date

    end_dates = pd.to_datetime(
        calendar["end_date"],
        format="%Y%m%d",
        errors="coerce"
    ).dt.date

    active = calendar[
        (calendar[weekday] == "1")
        & (start_dates <= today)
        & (end_dates >= today)
    ]

    active_services = set(active["service_id"])

    # Apply date-specific GTFS exceptions if available.
    exceptions_path = DATA_DIR / "calendar_dates.txt"

    if exceptions_path.exists():
        exceptions = load_gtfs("calendar_dates.txt")

        today_string = today.strftime("%Y%m%d")

        today_exceptions = exceptions[
            exceptions["date"] == today_string
        ]

        for _, row in today_exceptions.iterrows():
            service_id = row["service_id"]

            if row["exception_type"] == "1":
                active_services.add(service_id)

            elif row["exception_type"] == "2":
                active_services.discard(service_id)

    return active_services


# --------------------------------------------------
# 4. CONVERT GTFS TIME INTO DATETIME
# --------------------------------------------------

def convert_gtfs_time(service_date, time_string):

    try:
        hours, minutes, seconds = map(
            int, time_string.split(":")
        )

        midnight = datetime.combine(
            service_date,
            datetime.min.time()
        ).replace(tzinfo=TIMEZONE)

        return midnight + timedelta(
            hours=hours,
            minutes=minutes,
            seconds=seconds
        )

    except (ValueError, TypeError):
        return None


# --------------------------------------------------
# 5. SEARCH FOR BUS STOPS
# --------------------------------------------------

def search_stops(stops):

    query = input("\nEnter a bus stop name to search: ").strip()

    matches = stops[
        stops["stop_name"].str.contains(
            query,
            case=False,
            na=False,
            regex=False
        )
    ]

    if matches.empty:
        print("No matching bus stops found.")
        return None

    print("\nMatching bus stops:\n")

    print(
        matches[["stop_id", "stop_name"]]
        .head(20)
        .to_string(index=False)
    )

    stop_id = input("\nEnter the stop_id you want: ").strip()

    selected = stops[stops["stop_id"] == stop_id]

    if selected.empty:
        print("Invalid stop ID.")
        return None

    return selected.iloc[0]


# --------------------------------------------------
# 6. FIND UPCOMING DEPARTURES
# --------------------------------------------------

def find_departures(stop_id, active_services):

    trips = load_gtfs("trips.txt")
    routes = load_gtfs("routes.txt")

    active_trips = trips[
        trips["service_id"].isin(active_services)
    ].copy()

    active_trip_ids = set(active_trips["trip_id"])

    print("\nSearching the schedule. Please wait...")

    matching_chunks = []

    # Process the large stop_times file without
    # loading all 2.7 million rows into memory.

    for chunk in pd.read_csv(
        DATA_DIR / "stop_times.txt",
        dtype=str,
        keep_default_na=False,
        chunksize=200_000,
        encoding="utf-8-sig"
    ):

        matches = chunk[
            (chunk["stop_id"] == stop_id)
            & (chunk["trip_id"].isin(active_trip_ids))
        ]

        if not matches.empty:
            matching_chunks.append(matches)

    if not matching_chunks:
        print("No scheduled departures found.")
        return

    stop_times = pd.concat(
        matching_chunks,
        ignore_index=True
    )

    # Connect stop times to trips and routes.

    result = stop_times.merge(
        active_trips[
            ["trip_id", "route_id", "trip_headsign"]
        ],
        on="trip_id",
        how="left"
    )

    result = result.merge(
        routes[
            ["route_id", "route_short_name", "route_long_name"]
        ],
        on="route_id",
        how="left"
    )

    now = datetime.now(TIMEZONE)
    today = now.date()

    result["scheduled_datetime"] = result[
        "departure_time"
    ].apply(
        lambda value: convert_gtfs_time(today, value)
    )

    result = result[
        result["scheduled_datetime"].notna()
    ]

    result = result[
        result["scheduled_datetime"] >= now
    ]

    if result.empty:
        print("No upcoming departures for this stop today.")
        return

    result = result.sort_values("scheduled_datetime")

    result["route_name"] = result[
        "route_short_name"
    ].where(
        result["route_short_name"] != "",
        result["route_long_name"]
    )

    result["departure"] = result[
        "scheduled_datetime"
    ].dt.strftime("%H:%M:%S")

    result = result.drop_duplicates(
        subset=["trip_id", "stop_id", "stop_sequence"]
    )

    print("\n========== UPCOMING BUSES ==========\n")

    print(
        result[
            [
                "route_name",
                "trip_id",
                "trip_headsign",
                "departure"
            ]
        ].head(15).to_string(index=False)
    )

    print("\nThese are scheduled departures, not live bus ETAs.")


# --------------------------------------------------
# 7. MAIN PROGRAM
# --------------------------------------------------

def main():

    print("\n======================================")
    print("       WAITWISE AI TRANSPORT ENGINE")
    print("======================================")

    stops = load_gtfs("stops.txt")

    selected_stop = search_stops(stops)

    if selected_stop is None:
        return

    print("\nSelected stop:", selected_stop["stop_name"])
    print("Stop ID:", selected_stop["stop_id"])

    now = datetime.now(TIMEZONE)

    active_services = get_active_services(now.date())

    print("\nDate:", now.strftime("%d-%m-%Y"))
    print("Active services:", len(active_services))

    if not active_services:
        print("No active transport services found for today.")
        return

    find_departures(
        selected_stop["stop_id"],
        active_services
    )


if __name__ == "__main__":
    main()
