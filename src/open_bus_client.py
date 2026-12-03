import requests
from datetime import datetime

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

    return get_data(endpoint, params)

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

if __name__ == "__main__":
    route = find_route(
        line_number="110",
        date="2026-12-01",
        operator_ref=18,
        direction="2",
        alternative="0"
    )

    ride = find_scheduled_ride(
        route_id=route["id"],
        departure_time="2026-12-01T15:05:00+02:00"
    )

    print(f"Route ID: {route['id']}")
    print(f"Ride ID: {ride['id']}")
    print(f"Journey Ref: {ride['journey_ref']}")
    print(f"Start Time: {ride['start_time']}")
    print(f"End Time: {ride['end_time']}")