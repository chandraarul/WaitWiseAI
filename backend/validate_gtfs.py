
from pathlib import Path
import pandas as pd

# Project dataset location
DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
    / "Version1"
)

FILES = [
    "agency.txt",
    "routes.txt",
    "stops.txt",
    "trips.txt",
    "stop_times.txt",
    "calendar.txt",
    "shapes.txt",
    "feed_info.txt"
]


def load_file(filename):
    path = DATA_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")

    return pd.read_csv(path, dtype=str, encoding="utf-8-sig")


def main():
    print("\n========== WAITWISE GTFS VALIDATION ==========\n")

    data = {}

    for filename in FILES:
        df = load_file(filename)
        key = filename.replace(".txt", "")
        data[key] = df

        print(f"{filename}: {len(df):,} records")
        print("Columns:", list(df.columns))
        print()

    routes = data["routes"]
    stops = data["stops"]
    trips = data["trips"]
    stop_times = data["stop_times"]
    calendar = data["calendar"]

    # Check trip-to-route relationships
    valid_routes = set(routes["route_id"].dropna())
    invalid_routes = set(trips["route_id"].dropna()) - valid_routes

    # Check stop_times-to-trips relationships
    valid_trips = set(trips["trip_id"].dropna())
    referenced_trips = set(stop_times["trip_id"].dropna())

    missing_trips = referenced_trips - valid_trips

    # Check stop_times-to-stops relationships
    valid_stops = set(stops["stop_id"].dropna())
    referenced_stops = set(stop_times["stop_id"].dropna())

    missing_stops = referenced_stops - valid_stops

    # Check trip-to-calendar relationships
    valid_services = set(calendar["service_id"].dropna())
    trip_services = set(trips["service_id"].dropna())

    missing_services = trip_services - valid_services

    # Check duplicate trip IDs
    duplicate_trips = trips["trip_id"].duplicated().sum()

    # Check duplicate stop sequence within a trip
    duplicate_sequences = stop_times.duplicated(
        subset=["trip_id", "stop_sequence"]
    ).sum()

    print("\n========== RELATIONSHIP CHECKS ==========\n")

    print("Routes referenced by trips but missing:",
          len(invalid_routes))

    print("Stop-time trip IDs missing from trips.txt:",
          len(missing_trips))

    print("Stops referenced by stop_times but missing:",
          len(missing_stops))

    print("Trip service IDs missing from calendar.txt:",
          len(missing_services))

    print("Duplicate trip IDs:", duplicate_trips)

    print("Duplicate trip/stop-sequence pairs:",
          duplicate_sequences)

    print("\n========== SAMPLE MISMATCHES ==========\n")

    print("Missing trip IDs:", list(missing_trips)[:10])
    print("Missing stop IDs:", list(missing_stops)[:10])
    print("Missing route IDs:", list(invalid_routes)[:10])
    print("Missing service IDs:", list(missing_services)[:10])

    print("\n========== VALIDATION COMPLETE ==========\n")


if __name__ == "__main__":
    main()
