from datetime import datetime, date, timedelta

import pandas as pd

from journey_planner import find_direct_journeys_data
from transfer_planner import load_data, find_one_transfer_journeys


# --------------------------------------------------
# COMMON RESULT COLUMNS
# --------------------------------------------------

RESULT_COLUMNS = [
    "journey_type",
    "origin_stop_id",
    "destination_stop_id",
    "departure_datetime",
    "arrival_datetime",
    "journey_minutes",
    "route_details",
    "transfer_stop",
    "transfer_wait_minutes",
    "first_trip_id",
    "second_trip_id"
]


# --------------------------------------------------
# ROUTE NAME LOOKUP
# --------------------------------------------------

def get_route_name(route_id, routes):

    matching = routes[
        routes["route_id"] == route_id
    ]

    if matching.empty:
        return str(route_id)

    row = matching.iloc[0]

    short_name = row.get("route_short_name", "")
    long_name = row.get("route_long_name", "")

    if pd.notna(short_name) and str(short_name).strip():
        return str(short_name)

    if pd.notna(long_name) and str(long_name).strip():
        return str(long_name)

    return str(route_id)


# --------------------------------------------------
# SEARCH DIRECT AND TRANSFER JOURNEYS
# --------------------------------------------------

def search_journeys(
    origin_id,
    destination_id,
    current_datetime=None,
    max_results=10
):

    origin_id = str(origin_id)
    destination_id = str(destination_id)

    if origin_id == destination_id:
        raise ValueError(
            "Origin and destination cannot be the same."
        )

    now = current_datetime or datetime.now()

    stops, trips, routes, calendar = load_data()

    valid_stop_ids = set(stops["stop_id"].astype(str))

    if origin_id not in valid_stop_ids:
        raise ValueError("Invalid origin stop ID.")

    if destination_id not in valid_stop_ids:
        raise ValueError("Invalid destination stop ID.")

    stop_lookup = stops.set_index("stop_id")["stop_name"]

    all_journeys = []

    # Check yesterday's service date as well as today's.
    # This supports GTFS trips whose service times
    # extend beyond midnight.

    service_dates = [
        now.date() - timedelta(days=1),
        now.date()
    ]

    for service_date in service_dates:

        # ------------------------------------------
        # 1. DIRECT JOURNEYS
        # ------------------------------------------

        direct_results = find_direct_journeys_data(
            origin_id=origin_id,
            destination_id=destination_id,
            service_date=service_date,
            current_datetime=now,
            trips=trips,
            routes=routes,
            calendar=calendar
        )

        if not direct_results.empty:

            for _, row in direct_results.iterrows():

                all_journeys.append({
                    "journey_type": "direct",
                    "origin_stop_id": origin_id,
                    "destination_stop_id": destination_id,
                    "departure_datetime": row["departure_datetime"],
                    "arrival_datetime": row["arrival_datetime"],
                    "journey_minutes": row["journey_minutes"],
                    "route_details": row["route_details"],
                    "transfer_stop": None,
                    "transfer_wait_minutes": 0.0,
                    "first_trip_id": row["first_trip_id"],
                    "second_trip_id": None
                })

        # ------------------------------------------
        # 2. ONE-TRANSFER JOURNEYS
        # ------------------------------------------

        transfer_results = find_one_transfer_journeys(
            origin_id=origin_id,
            destination_id=destination_id,
            service_date=service_date,
            current_datetime=now,
            trips=trips,
            calendar=calendar
        )

        if isinstance(transfer_results, pd.DataFrame) and not transfer_results.empty or isinstance(transfer_results, list) and len(transfer_results) > 0:

            for _, row in transfer_results.iterrows():

                first_route = get_route_name(
                    row["first_route_id"],
                    routes
                )

                second_route = get_route_name(
                    row["second_route_id"],
                    routes
                )

                transfer_stop_id = str(
                    row["transfer_stop_id"]
                )

                transfer_stop_name = stop_lookup.get(
                    transfer_stop_id,
                    "Unknown stop"
                )

                all_journeys.append({
                    "journey_type": "one_transfer",
                    "origin_stop_id": origin_id,
                    "destination_stop_id": destination_id,
                    "departure_datetime": row["departure_datetime"],
                    "arrival_datetime": row["arrival_datetime"],
                    "journey_minutes": row["journey_minutes"],
                    "route_details": (
                        f"{first_route} -> {second_route}"
                        + (
                            f" via {transfer_stop_name}"
                            if transfer_stop_name
                            and transfer_stop_name != "Unknown stop"
                            else ""
                        )
                    ),
                    "transfer_stop": transfer_stop_name,
                    "transfer_wait_minutes": (
                        row["transfer_wait_minutes"]
                    ),
                    "first_trip_id": row["first_trip_id"],
                    "second_trip_id": row["second_trip_id"]
                })

    # ----------------------------------------------
    # 3. COMBINE RESULTS
    # ----------------------------------------------

    if not all_journeys:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    results = pd.DataFrame(all_journeys)

    # Remove exact duplicate journey options.

    results = results.drop_duplicates(
        subset=[
            "journey_type",
            "first_trip_id",
            "second_trip_id",
            "departure_datetime",
            "transfer_stop"
        ]
    )

    # ----------------------------------------------
    # 4. RANK JOURNEYS
    # ----------------------------------------------
    # Primary:   earliest feasible departure
    # Secondary: earliest arrival
    # Tertiary:  shortest total journey duration
    # Quaternary: shortest transfer waiting time

    results = results.sort_values(
        by=[
            "departure_datetime",
            "arrival_datetime",
            "journey_minutes",
            "transfer_wait_minutes"
        ],
        ascending=True
    )

    return results[RESULT_COLUMNS].head(
        max_results
    ).reset_index(drop=True)


# --------------------------------------------------
# DISPLAY RESULTS
# --------------------------------------------------

def main():

    print("\n====================================")
    print("       WAITWISE JOURNEY SERVICE")
    print("====================================")

    origin_id = input("\nEnter origin stop ID: ").strip()
    destination_id = input("Enter destination stop ID: ").strip()

    try:

        print("\nSearching for direct and transfer journeys...")

        results = search_journeys(
            origin_id,
            destination_id
        )

        if results.empty:
            print("\nNo feasible journeys found.")
            return

        for number, (_, row) in enumerate(
            results.iterrows(),
            start=1
        ):

            print(f"\nOption {number}")
            print("------------------------------------")

            print("Journey type:", row["journey_type"])
            print("Routes:", row["route_details"])

            print(
                "Departure:",
                row["departure_datetime"].strftime(
                    "%d-%m-%Y %H:%M"
                )
            )

            print(
                "Arrival:",
                row["arrival_datetime"].strftime(
                    "%d-%m-%Y %H:%M"
                )
            )

            print(
                "Total duration:",
                round(row["journey_minutes"], 1),
                "minutes"
            )

            if row["journey_type"] == "one_transfer":

                print("Transfer stop:", row["transfer_stop"])

                print(
                    "Transfer waiting:",
                    round(row["transfer_wait_minutes"], 1),
                    "minutes"
                )

        print(
            "\nNote: These are scheduled GTFS journeys, "
            "not live bus ETAs."
        )

    except (ValueError, FileNotFoundError) as error:
        print("\nError:", error)


if __name__ == "__main__":
    main()