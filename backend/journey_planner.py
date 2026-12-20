
from pathlib import Path
from datetime import datetime, time as dtime, timedelta
import pandas as pd

# Shared, cached endpoint scan over stop_times.txt.  Importing the
# transfer planner here is safe: it does not import this module.
from transfer_planner import get_endpoint_stop_rows


# ------------------------------------------
# DATASET PATH
# ------------------------------------------

DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
    / "Version1"
)


def load_file(filename):
    return pd.read_csv(
        DATA_DIR / filename,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig"
    )


# ------------------------------------------
# ACTIVE SERVICES
# ------------------------------------------

def get_active_services():

    calendar = load_file("calendar.txt")

    today = datetime.now().date()
    weekday = today.strftime("%A").lower()

    calendar["start"] = pd.to_datetime(
        calendar["start_date"],
        format="%Y%m%d"
    ).dt.date

    calendar["end"] = pd.to_datetime(
        calendar["end_date"],
        format="%Y%m%d"
    ).dt.date

    active = calendar[
        (calendar[weekday] == "1")
        & (calendar["start"] <= today)
        & (calendar["end"] >= today)
    ]

    return set(active["service_id"])


# ------------------------------------------
# STOP SEARCH
# ------------------------------------------


def choose_stop(stops, message):

    while True:

        query = input(message).strip()

        # First, check whether the input is an exact stop ID.
        exact_id = stops[
            stops["stop_id"].astype(str) == query
        ]

        if not exact_id.empty:
            return exact_id.iloc[0]

        # Otherwise, search by stop name.
        matches = stops[
            stops["stop_name"].str.contains(
                query,
                case=False,
                regex=False,
                na=False
            )
        ]

        if matches.empty:
            print("No matching stops. Try another name or stop ID.")
            continue

        matches = matches.head(15).reset_index(drop=True)

        print("\nMatching stops:")

        for index, row in matches.iterrows():
            print(
                f"{index + 1}. {row['stop_name']} "
                f"(ID: {row['stop_id']})"
            )

        choice = input(
            "\nEnter selection number OR stop ID: "
        ).strip()

        # Accept a stop ID from the displayed matches.
        selected = matches[
            matches["stop_id"].astype(str) == choice
        ]

        if not selected.empty:
            return selected.iloc[0]

        # Accept a menu selection number.
        if choice.isdigit():
            index = int(choice) - 1

            if 0 <= index < len(matches):
                return matches.iloc[index]

        print("Invalid selection. Try again.")

def format_gtfs_time(value):

    total = time_to_seconds(value)

    if total is None:
        return "Invalid"

    hours = total // 3600
    minutes = (total % 3600) // 60

    return f"{hours:02d}:{minutes:02d}"


def format_duration(seconds):

    minutes = seconds // 60
    hours = minutes // 60
    remaining_minutes = minutes % 60

    if hours:
        return f"{hours} hr {remaining_minutes} min"

    return f"{remaining_minutes} min"


# ------------------------------------------
# FIND DIRECT JOURNEYS
# ------------------------------------------

def find_direct_journeys(origin_id, destination_id):

    trips = load_file("trips.txt")
    routes = load_file("routes.txt")

    active_services = get_active_services()

    active_trips = trips[
        trips["service_id"].isin(active_services)
    ].copy()

    active_trip_ids = set(active_trips["trip_id"])

    print("\nSearching for direct bus journeys...")

    selected_rows = []

    # Read the large GTFS file in manageable chunks.

    for chunk in pd.read_csv(
        DATA_DIR / "stop_times.txt",
        dtype=str,
        keep_default_na=False,
        usecols=[
            "trip_id",
            "arrival_time",
            "departure_time",
            "stop_id",
            "stop_sequence"
        ],
        chunksize=250_000,
        encoding="utf-8-sig"
    ):

        relevant = chunk[
            chunk["stop_id"].isin(
                [origin_id, destination_id]
            )
            & chunk["trip_id"].isin(active_trip_ids)
        ]

        if not relevant.empty:
            selected_rows.append(relevant)

    if not selected_rows:
        print("No matching journeys found.")
        return

    selected = pd.concat(
        selected_rows,
        ignore_index=True
    )

    selected["stop_sequence"] = pd.to_numeric(
        selected["stop_sequence"],
        errors="coerce"
    )

    # Separate origin and destination records.

    origin_rows = selected[
        selected["stop_id"] == origin_id
    ].rename(
        columns={
            "arrival_time": "origin_arrival",
            "departure_time": "origin_departure",
            "stop_sequence": "origin_sequence"
        }
    )

    destination_rows = selected[
        selected["stop_id"] == destination_id
    ].rename(
        columns={
            "arrival_time": "destination_arrival",
            "departure_time": "destination_departure",
            "stop_sequence": "destination_sequence"
        }
    )

    # Match both stops on the same trip.

    journeys = origin_rows.merge(
        destination_rows,
        on="trip_id",
        how="inner"
    )

    # Destination must occur after origin.

    journeys = journeys[
        journeys["origin_sequence"]
        < journeys["destination_sequence"]
    ].copy()

    if journeys.empty:
        print("No direct bus journey found between these stops.")
        return

    # Attach route information.

    journeys = journeys.merge(
        active_trips[
            ["trip_id", "route_id", "trip_headsign"]
        ],
        on="trip_id",
        how="left"
    )

    journeys = journeys.merge(
        routes[
            ["route_id", "route_short_name", "route_long_name"]
        ],
        on="route_id",
        how="left"
    )

    journeys["departure_seconds"] = journeys[
        "origin_departure"
    ].apply(time_to_seconds)

    journeys["arrival_seconds"] = journeys[
        "destination_arrival"
    ].apply(time_to_seconds)

    journeys = journeys.dropna(
        subset=["departure_seconds", "arrival_seconds"]
    )

    journeys["duration_seconds"] = (
        journeys["arrival_seconds"]
        - journeys["departure_seconds"]
    )

    # Remove invalid or reversed journeys.

    journeys = journeys[
        journeys["duration_seconds"] > 0
    ]

    # Filter departures that have not yet passed.

    now = datetime.now()

    current_seconds = (
        now.hour * 3600
        + now.minute * 60
        + now.second
    )

    journeys = journeys[
        journeys["departure_seconds"] >= current_seconds
    ]

    if journeys.empty:
        print("No remaining direct departures today.")
        return

    journeys["route_name"] = journeys[
        "route_short_name"
    ].where(
        journeys["route_short_name"] != "",
        journeys["route_long_name"]
    )

    journeys["duration"] = journeys[
        "duration_seconds"
    ].astype(int).apply(format_duration)

    journeys["departure"] = journeys[
        "origin_departure"
    ].apply(format_gtfs_time)

    journeys["arrival"] = journeys[
        "destination_arrival"
    ].apply(format_gtfs_time)

    journeys = journeys.sort_values(
        "departure_seconds"
    )

    journeys = journeys.drop_duplicates(
        subset=["trip_id"]
    )

    print("\n========== DIRECT JOURNEYS ==========\n")

    print(
        journeys[
            [
                "route_name",
                "trip_id",
                "departure",
                "arrival",
                "duration",
                "trip_headsign"
            ]
        ].head(15).to_string(index=False)
    )

    print(
        "\nNote: Results are based on scheduled GTFS times, "
        "not live vehicle tracking."
    )


# ------------------------------------------
# MAIN
# ------------------------------------------

def main():

    print("\n====================================")
    print("       WAITWISE JOURNEY PLANNER")
    print("====================================")

    print("Computer time:", datetime.now().strftime("%H:%M:%S"))

    stops = load_file("stops.txt")

    origin = choose_stop(
        stops,
        "\nEnter your origin stop: "
    )

    destination = choose_stop(
        stops,
        "\nEnter your destination stop: "
    )

    if origin["stop_id"] == destination["stop_id"]:
        print("Origin and destination cannot be the same.")
        return

    print("\nOrigin:", origin["stop_name"])
    print("Destination:", destination["stop_name"])

    find_direct_journeys(
        origin["stop_id"],
        destination["stop_id"]
    )

def time_to_seconds(value):
    """Convert GTFS HH:MM:SS into seconds, including hours above 24."""

    if pd.isna(value) or not str(value).strip():
        return None

    try:
        hours, minutes, seconds = map(int, str(value).split(":"))
        return hours * 3600 + minutes * 60 + seconds
    except (ValueError, AttributeError):
        return None


def service_datetime(service_date, seconds):
    """Convert GTFS service time into a datetime."""

    midnight = datetime.combine(service_date, dtime.min)

    return midnight + timedelta(seconds=int(seconds))
def find_direct_journeys_data(
    origin_id,
    destination_id,
    service_date,
    current_datetime,
    trips,
    routes,
    calendar
):
    # Find services operating on the requested service date.

    weekday = service_date.strftime("%A").lower()

    start_dates = pd.to_datetime(
        calendar["start_date"].astype(str),
        format="%Y%m%d",
        errors="coerce"
    )

    end_dates = pd.to_datetime(
        calendar["end_date"].astype(str),
        format="%Y%m%d",
        errors="coerce"
    )

    active_mask = (
        (calendar[weekday].astype(str) == "1")
        & (start_dates.dt.date <= service_date)
        & (end_dates.dt.date >= service_date)
    )

    active_services = set(
        calendar.loc[active_mask, "service_id"].astype(str)
    )

    active_trips = trips[
        trips["service_id"].astype(str).isin(active_services)
    ].copy()

    active_trip_ids = set(active_trips["trip_id"].astype(str))

    if not active_trip_ids:
        return pd.DataFrame()

    # Read only the two endpoint stops from stop_times.
    #
    # Uses the shared cached endpoint scan: one full pass over
    # stop_times.txt per stop pair instead of one per direct search.
    # Row content matches the previous private chunked scan exactly —
    # rows for the two stops restricted to the active trip set — so the
    # downstream journey construction below is unchanged.

    endpoint_rows = get_endpoint_stop_rows(
        origin_id,
        destination_id
    )

    selected_parts = [
        endpoint_rows[
            endpoint_rows["trip_id"].isin(active_trip_ids)
        ]
    ]

    selected_parts = [
        part for part in selected_parts if not part.empty
    ]

    if not selected_parts:
        return pd.DataFrame()

    selected = pd.concat(selected_parts, ignore_index=True)

    selected["stop_sequence"] = pd.to_numeric(
        selected["stop_sequence"],
        errors="coerce"
    )

    # Extract origin departures.

    origin_rows = selected[
        selected["stop_id"] == origin_id
    ][
        ["trip_id", "departure_time", "stop_sequence"]
    ].rename(
        columns={
            "departure_time": "origin_departure",
            "stop_sequence": "origin_sequence"
        }
    )

    # Extract destination arrivals.

    destination_rows = selected[
        selected["stop_id"] == destination_id
    ][
        ["trip_id", "arrival_time", "stop_sequence"]
    ].rename(
        columns={
            "arrival_time": "destination_arrival",
            "stop_sequence": "destination_sequence"
        }
    )

    # Both stops must belong to the same trip.

    journeys = origin_rows.merge(
        destination_rows,
        on="trip_id",
        how="inner"
    )

    # Destination must occur after origin.

    journeys = journeys[
        journeys["origin_sequence"] < journeys["destination_sequence"]
    ].copy()

    if journeys.empty:
        return pd.DataFrame()

    journeys["departure_seconds"] = (
        journeys["origin_departure"].map(time_to_seconds)
    )

    journeys["arrival_seconds"] = (
        journeys["destination_arrival"].map(time_to_seconds)
    )

    journeys = journeys.dropna(
        subset=["departure_seconds", "arrival_seconds"]
    )

    journeys["departure_datetime"] = journeys[
        "departure_seconds"
    ].map(
        lambda seconds: service_datetime(service_date, seconds)
    )

    journeys["arrival_datetime"] = journeys[
        "arrival_seconds"
    ].map(
        lambda seconds: service_datetime(service_date, seconds)
    )

    journeys = journeys[
        (journeys["departure_datetime"] >= current_datetime)
        & (journeys["arrival_datetime"] > journeys["departure_datetime"])
    ].copy()

    if journeys.empty:
        return pd.DataFrame()

    journeys["journey_minutes"] = (
        journeys["arrival_datetime"] - journeys["departure_datetime"]
    ).dt.total_seconds() / 60

    # Attach route details.

    journeys = journeys.merge(
        active_trips[["trip_id", "route_id", "trip_headsign"]],
        on="trip_id",
        how="left"
    )

    journeys = journeys.merge(
        routes[["route_id", "route_short_name", "route_long_name"]],
        on="route_id",
        how="left"
    )

    journeys["route_name"] = journeys["route_short_name"].where(
        journeys["route_short_name"].notna()
        & (journeys["route_short_name"] != ""),
        journeys["route_long_name"]
    )

    journeys["journey_type"] = "direct"
    journeys["origin_stop_id"] = origin_id
    journeys["destination_stop_id"] = destination_id
    journeys["transfer_stop"] = None
    journeys["transfer_wait_minutes"] = 0.0
    journeys["first_trip_id"] = journeys["trip_id"]
    journeys["second_trip_id"] = None
    journeys["route_details"] = journeys["route_name"]

    journeys = journeys.drop_duplicates(
        subset=["trip_id", "departure_datetime"]
    )

    return journeys[
        [
            "journey_type",
            "origin_stop_id",
            "destination_stop_id",
            "departure_datetime",
            "arrival_datetime",
            "journey_minutes",
            "route_details",
            "route_name",
            "transfer_stop",
            "transfer_wait_minutes",
            "first_trip_id",
            "second_trip_id",
            "trip_headsign"
        ]
    ].reset_index(drop=True)
if __name__ == "__main__":
    main()
