
from pathlib import Path
from datetime import datetime, date, time, timedelta
import pandas as pd

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "raw" / "Version1"

STOP_TIMES_FILE = DATA_DIR / "stop_times.txt"
STOPS_FILE = DATA_DIR / "stops.txt"
TRIPS_FILE = DATA_DIR / "trips.txt"
ROUTES_FILE = DATA_DIR / "routes.txt"
CALENDAR_FILE = DATA_DIR / "calendar.txt"

CHUNK_SIZE = 200000

MIN_TRANSFER_MINUTES = 5
MAX_TRANSFER_MINUTES = 120
MAX_RESULTS = 10


# --------------------------------------------------
# GTFS TIME CONVERSION
# Supports times such as 25:15:00
# --------------------------------------------------

def gtfs_time_to_seconds(value):
    if pd.isna(value):
        return None

    try:
        hours, minutes, seconds = map(int, str(value).split(":"))
        return hours * 3600 + minutes * 60 + seconds
    except (ValueError, AttributeError):
        return None


def service_datetime(service_date, gtfs_seconds):
    midnight = datetime.combine(service_date, time.min)
    return midnight + timedelta(seconds=int(gtfs_seconds))


# --------------------------------------------------
# LOAD STATIC DATA
# --------------------------------------------------

def load_data():
    required_files = [
        STOP_TIMES_FILE,
        STOPS_FILE,
        TRIPS_FILE,
        ROUTES_FILE,
        CALENDAR_FILE
    ]

    for file in required_files:
        if not file.exists():
            raise FileNotFoundError(f"Missing GTFS file: {file}")

    stops = pd.read_csv(
        STOPS_FILE,
        dtype={"stop_id": str}
    )

    trips = pd.read_csv(
        TRIPS_FILE,
        dtype={
            "trip_id": str,
            "route_id": str,
            "service_id": str
        }
    )

    routes = pd.read_csv(
        ROUTES_FILE,
        dtype={
            "route_id": str,
            "route_short_name": str,
            "route_long_name": str
        }
    )

    calendar = pd.read_csv(
        CALENDAR_FILE,
        dtype={"service_id": str}
    )

    return stops, trips, routes, calendar


# --------------------------------------------------
# FIND ACTIVE SERVICES FOR A SERVICE DATE
# --------------------------------------------------

def get_active_services(calendar, service_date):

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

    active = (
        (calendar[weekday] == 1)
        & (start_dates.dt.date <= service_date)
        & (end_dates.dt.date >= service_date)
    )

    return set(calendar.loc[active, "service_id"].astype(str))


# --------------------------------------------------
# READ STOP TIMES FOR ORIGIN AND DESTINATION
# --------------------------------------------------

def find_endpoint_times(origin_id, destination_id, active_trip_ids):

    origin_parts = []
    destination_parts = []

    columns = [
        "trip_id",
        "arrival_time",
        "departure_time",
        "stop_id",
        "stop_sequence"
    ]

    for chunk in pd.read_csv(
        STOP_TIMES_FILE,
        usecols=columns,
        dtype={
            "trip_id": str,
            "stop_id": str,
            "arrival_time": str,
            "departure_time": str
        },
        chunksize=CHUNK_SIZE
    ):

        relevant = chunk[
            chunk["trip_id"].isin(active_trip_ids)
        ]

        origin_rows = relevant[
            relevant["stop_id"] == origin_id
        ]

        destination_rows = relevant[
            relevant["stop_id"] == destination_id
        ]

        if not origin_rows.empty:
            origin_parts.append(origin_rows)

        if not destination_rows.empty:
            destination_parts.append(destination_rows)

    if not origin_parts or not destination_parts:
        return pd.DataFrame(), pd.DataFrame()

    return (
        pd.concat(origin_parts, ignore_index=True),
        pd.concat(destination_parts, ignore_index=True)
    )


# --------------------------------------------------
# LOAD ALL STOP TIMES FOR RELEVANT TRIPS
# --------------------------------------------------

def load_relevant_stop_times(trip_ids):

    parts = []

    columns = [
        "trip_id",
        "arrival_time",
        "departure_time",
        "stop_id",
        "stop_sequence"
    ]

    for chunk in pd.read_csv(
        STOP_TIMES_FILE,
        usecols=columns,
        dtype={
            "trip_id": str,
            "stop_id": str,
            "arrival_time": str,
            "departure_time": str
        },
        chunksize=CHUNK_SIZE
    ):

        relevant = chunk[
            chunk["trip_id"].isin(trip_ids)
        ]

        if not relevant.empty:
            parts.append(relevant)

    if not parts:
        return pd.DataFrame()

    return pd.concat(parts, ignore_index=True)


# --------------------------------------------------
# FIND ONE-TRANSFER JOURNEYS
# --------------------------------------------------

def find_one_transfer_journeys(
    origin_id,
    destination_id,
    service_date,
    current_datetime,
    trips,
    calendar
):

    active_services = get_active_services(
        calendar,
        service_date
    )

    active_trips = trips[
        trips["service_id"].isin(active_services)
    ]

    active_trip_ids = set(
        active_trips["trip_id"].astype(str)
    )

    if not active_trip_ids:
        return []

    # Find trips serving the two endpoints.

    origin_rows, destination_rows = find_endpoint_times(
        origin_id,
        destination_id,
        active_trip_ids
    )

    if origin_rows.empty or destination_rows.empty:
        return []

    first_trip_ids = set(origin_rows["trip_id"])
    second_trip_ids = set(destination_rows["trip_id"])

    relevant_trip_ids = first_trip_ids | second_trip_ids

    all_times = load_relevant_stop_times(
        relevant_trip_ids
    )

    if all_times.empty:
        return []

    # Prepare origin departures.

    origin_data = origin_rows[
        ["trip_id", "stop_sequence", "departure_time"]
    ].copy()

    origin_data = origin_data.rename(
        columns={
            "stop_sequence": "origin_sequence",
            "departure_time": "origin_departure"
        }
    )

    # Prepare destination arrivals.

    destination_data = destination_rows[
        ["trip_id", "stop_sequence", "arrival_time"]
    ].copy()

    destination_data = destination_data.rename(
        columns={
            "stop_sequence": "destination_sequence",
            "arrival_time": "destination_arrival"
        }
    )

    # --------------------------------------------------
    # FIRST BUS:
    # Origin -> Possible transfer stop
    # --------------------------------------------------

    first = origin_data.merge(
        all_times,
        on="trip_id",
        how="inner"
    )

    first = first[
        first["stop_sequence"] > first["origin_sequence"]
    ].copy()

    first["origin_seconds"] = (
        first["origin_departure"].map(gtfs_time_to_seconds)
    )

    first["transfer_arrival_seconds"] = (
        first["arrival_time"].map(gtfs_time_to_seconds)
    )

    first = first.dropna(
        subset=["origin_seconds", "transfer_arrival_seconds"]
    )

    first = first.rename(
        columns={
            "trip_id": "first_trip_id",
            "stop_id": "transfer_stop_id",
            "stop_sequence": "first_transfer_sequence"
        }
    )

    # --------------------------------------------------
    # SECOND BUS:
    # Transfer stop -> Destination
    # --------------------------------------------------

    second = destination_data.merge(
        all_times,
        on="trip_id",
        how="inner"
    )

    second = second[
        second["stop_sequence"] < second["destination_sequence"]
    ].copy()

    second["transfer_departure_seconds"] = (
        second["departure_time"].map(gtfs_time_to_seconds)
    )

    second["destination_arrival_seconds"] = (
        second["destination_arrival"].map(gtfs_time_to_seconds)
    )

    second = second.dropna(
        subset=[
            "transfer_departure_seconds",
            "destination_arrival_seconds"
        ]
    )

    second = second.rename(
        columns={
            "trip_id": "second_trip_id",
            "stop_id": "transfer_stop_id",
            "stop_sequence": "second_transfer_sequence"
        }
    )

    # --------------------------------------------------
    # MATCH BOTH BUSES AT THE SAME TRANSFER STOP
    # --------------------------------------------------

    connections = first.merge(
        second,
        on="transfer_stop_id",
        how="inner",
        suffixes=("_first", "_second")
    )

    if connections.empty:
        return []

    # A transfer must involve two different trips.

    connections = connections[
        connections["first_trip_id"]
        != connections["second_trip_id"]
    ].copy()

    # Convert GTFS service times into actual datetimes.

    connections["departure_datetime"] = (
        connections["origin_seconds"].apply(
            lambda x: service_datetime(service_date, x)
        )
    )

    connections["transfer_arrival_datetime"] = (
        connections["transfer_arrival_seconds"].apply(
            lambda x: service_datetime(service_date, x)
        )
    )

    connections["transfer_departure_datetime"] = (
        connections["transfer_departure_seconds"].apply(
            lambda x: service_datetime(service_date, x)
        )
    )

    connections["arrival_datetime"] = (
        connections["destination_arrival_seconds"].apply(
            lambda x: service_datetime(service_date, x)
        )
    )

    # Filter departures that have not already passed.

    connections = connections[
        connections["departure_datetime"] >= current_datetime
    ]

    # Calculate transfer waiting time.

    connections["transfer_wait_minutes"] = (
        connections["transfer_departure_datetime"]
        - connections["transfer_arrival_datetime"]
    ).dt.total_seconds() / 60

    connections = connections[
        (connections["transfer_wait_minutes"] >= MIN_TRANSFER_MINUTES)
        & (connections["transfer_wait_minutes"] <= MAX_TRANSFER_MINUTES)
    ]

    # Destination must be reached after the origin departure.

    connections = connections[
        connections["arrival_datetime"]
        > connections["departure_datetime"]
    ]

    # Calculate total journey duration.

    connections["journey_minutes"] = (
        connections["arrival_datetime"]
        - connections["departure_datetime"]
    ).dt.total_seconds() / 60

    # --------------------------------------------------
    # ADD ROUTE INFORMATION
    # --------------------------------------------------

    trip_lookup = trips.set_index("trip_id")

    connections["first_route_id"] = (
        connections["first_trip_id"].map(
            trip_lookup["route_id"]
        )
    )

    connections["second_route_id"] = (
        connections["second_trip_id"].map(
            trip_lookup["route_id"]
        )
    )

    # Rank the feasible connections by departure time first,
    # then arrival time, duration, and transfer wait.
    connections = connections.sort_values(
        by=[
            "departure_datetime",
            "arrival_datetime",
            "journey_minutes",
            "transfer_wait_minutes"
        ]
    )

# Multiple interchange stops can occur between the same
# pair of trips. Show the best interchange for each pair
# as one journey option.
    connections = connections.drop_duplicates(
    subset=["first_trip_id", "second_trip_id"],
    keep="first"
)

    return connections.head(MAX_RESULTS)



# --------------------------------------------------
# DISPLAY RESULTS
# --------------------------------------------------

def main():

    print("\n====================================")
    print("       WAITWISE TRANSFER PLANNER")
    print("====================================")

    stops, trips, routes, calendar = load_data()

    print("\nAvailable stops can be searched using their IDs.")

    origin_id = input("Enter origin stop ID: ").strip()
    destination_id = input("Enter destination stop ID: ").strip()

    origin = stops[stops["stop_id"] == origin_id]
    destination = stops[stops["stop_id"] == destination_id]

    if origin.empty or destination.empty:
        print("Invalid origin or destination stop ID.")
        return

    if origin_id == destination_id:
        print("Origin and destination cannot be the same stop.")
        return

    print("\nOrigin:", origin.iloc[0]["stop_name"])
    print("Destination:", destination.iloc[0]["stop_name"])

    now = datetime.now()

    print("\nComputer time:", now.strftime("%Y-%m-%d %H:%M:%S"))
    print("\nSearching for one-transfer journeys...")

    # Check yesterday as well as today, so GTFS trips
    # extending beyond midnight can be considered.

    results = []

    for service_date in [date.today() - timedelta(days=1), date.today()]:

        journeys = find_one_transfer_journeys(
            origin_id,
            destination_id,
            service_date,
            now,
            trips,
            calendar
        )

        if not journeys.empty if isinstance(journeys, pd.DataFrame) else False:
            results.append(journeys)

    if not results:
        print("\nNo feasible one-transfer journeys found.")
        print("This does not prove that no multi-transfer journey exists.")
        return

    final_results = pd.concat(results, ignore_index=True)

    final_results = final_results.sort_values(
        by=[
            "departure_datetime",
            "arrival_datetime",
            "journey_minutes",
            "transfer_wait_minutes"
        ]
    ).head(MAX_RESULTS)

    stop_lookup = stops.set_index("stop_id")["stop_name"]

    route_lookup = routes.set_index("route_id")

    print("\n========== JOURNEY OPTIONS ==========")

    for number, (_, row) in enumerate(final_results.iterrows(), 1):

        transfer_name = stop_lookup.get(
            row["transfer_stop_id"],
            "Unknown stop"
        )

        first_route = row["first_route_id"]
        second_route = row["second_route_id"]

        first_name = route_lookup.loc[first_route, "route_short_name"] \
            if first_route in route_lookup.index else first_route

        second_name = route_lookup.loc[second_route, "route_short_name"] \
            if second_route in route_lookup.index else second_route

        print(f"\nOption {number}")
        print("------------------------------------")

        print("First bus route:", first_name)
        print(
            "Departure:",
            row["departure_datetime"].strftime("%d-%m-%Y %H:%M:%S")
        )

        print("Transfer stop:", transfer_name)

        print(
            "First bus arrives:",
            row["transfer_arrival_datetime"].strftime("%H:%M:%S")
        )

        print(
            "Second bus departs:",
            row["transfer_departure_datetime"].strftime("%H:%M:%S")
        )

        print("Second bus route:", second_name)

        print(
            "Destination arrival:",
            row["arrival_datetime"].strftime("%d-%m-%Y %H:%M:%S")
        )

        print(
            "Transfer waiting:",
            round(row["transfer_wait_minutes"], 1),
            "minutes"
        )

        print(
            "Total journey duration:",
            round(row["journey_minutes"], 1),
            "minutes"
        )

    print("\nThese are scheduled journeys, not live bus ETAs.")


if __name__ == "__main__":
    main()
