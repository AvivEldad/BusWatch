import requests
from datetime import datetime, timedelta

BASE_URL = "https://open-bus-stride-api.hasadna.org.il"


def get_data(endpoint, params):
    response = requests.get(
        f"{BASE_URL}{endpoint}",
        params=params,
        timeout=30
    )

    response.raise_for_status()

    return response.json()


def get_routes(line_number, date):
    endpoint = "/gtfs_routes/list"

    params = {
        "route_short_name": line_number,
        "date_from": date,
        "date_to": date,
        "limit": 100
    }

    return get_all_data(endpoint, params)

def find_route(line_number, date, operator_ref, direction, alternative):
    routes = get_routes(line_number, date)

    matching_routes = [
        route for route in routes
        if route["operator_ref"] == operator_ref
        and str(route["route_direction"]) == str(direction)
        and str(route["route_alternative"]) == str(alternative)
    ]

    if len(matching_routes) == 0:
        raise ValueError("No matching route found")

    if len(matching_routes) > 1:
        raise ValueError("Multiple matching routes found")

    return matching_routes[0]

def get_scheduled_rides(route_id):
    endpoint = "/gtfs_rides/list"

    params = {
        "gtfs_route_id": route_id,
        "limit": 1000
    }

    return get_data(endpoint, params)


def find_scheduled_ride(route_id, departure_time):
    rides = get_scheduled_rides(route_id)

    target_time = datetime.fromisoformat(departure_time)

    matching_rides = [
        ride for ride in rides
        if ride["start_time"] is not None
        and datetime.fromisoformat(ride["start_time"]) == target_time
    ]

    if len(matching_rides) == 0:
        raise ValueError("No matching scheduled ride found")

    if len(matching_rides) > 1:
        raise ValueError("Multiple matching scheduled rides found")

    return matching_rides[0]

def get_scheduled_ride_stops(ride_id, stop_code=None):
    endpoint = "/gtfs_ride_stops/list"

    params = {
        "gtfs_ride_ids": str(ride_id),
        "limit": 100
    }

    if stop_code is not None:
        params["gtfs_stop__code"] = stop_code

    return get_data(endpoint, params)


def find_scheduled_stop(ride_id, stop_code):
    stops = get_scheduled_ride_stops(ride_id, stop_code)

    if len(stops) == 0:
        raise ValueError("No matching stop found")

    if len(stops) > 1:
        raise ValueError("Multiple matching stops found")

    stop = stops[0]

    if stop["arrival_time"] is None:
        raise ValueError("Scheduled arrival time is missing")

    return stop

def get_siri_rides(line_ref, operator_ref, departure_time):
    endpoint = "/siri_rides/list"

    target_time = datetime.fromisoformat(departure_time)

    params = {
        "siri_route__line_refs": str(line_ref),
        "siri_route__operator_refs": str(operator_ref),
        "scheduled_start_time_from": (
            target_time - timedelta(minutes=5)
        ).isoformat(),
        "scheduled_start_time_to": (
            target_time + timedelta(minutes=5)
        ).isoformat(),
        "limit": 100
    }

    return get_data(endpoint, params)


def find_siri_ride(line_ref, operator_ref, scheduled_ride):
    departure_time = scheduled_ride["start_time"]
    target_time = datetime.fromisoformat(departure_time)

    siri_rides = get_siri_rides(
        line_ref,
        operator_ref,
        departure_time
    )

    matching_rides = [
        ride for ride in siri_rides
        if datetime.fromisoformat(
            ride["scheduled_start_time"]
        ) == target_time
    ]

    if len(matching_rides) == 0:
        raise ValueError("No matching SIRI ride found")

    if len(matching_rides) > 1:
        raise ValueError("Multiple matching SIRI rides found")

    siri_ride = matching_rides[0]

    linked_id = siri_ride.get("gtfs_ride_id")

    if linked_id is not None:
        if linked_id != scheduled_ride["id"]:
            raise ValueError("GTFS ride ID mismatch")

    return siri_ride
def get_all_data(endpoint, params):
    results = []
    limit = 100
    offset = 0

    while True:
        page_params = {
            **params,
            "limit": limit,
            "offset": offset,
            "order_by": "id asc"
        }

        page = get_data(endpoint, page_params)

        if not isinstance(page, list):
            raise ValueError("Unexpected API response")

        results.extend(page)

        if len(page) < limit:
            break

        offset += len(page)

    return results

def get_siri_ride_stops(siri_ride_id):
    return get_all_data(
        "/siri_ride_stops/list",
        {
            "siri_ride_ids": str(siri_ride_id)
        }
    )


def find_siri_stop(siri_ride_id, stop_code):
    stops = get_siri_ride_stops(siri_ride_id)

    matching_stops = [
        stop for stop in stops
        if str(stop["siri_stop__code"]) == str(stop_code)
    ]

    if len(matching_stops) != 1:
        raise ValueError("Missing or ambiguous SIRI stop")

    return matching_stops[0]

def get_vehicle_locations(siri_ride_id):
    return get_all_data(
        "/siri_vehicle_locations/list",
        {
            "siri_rides__ids": str(siri_ride_id)
        }
    )
