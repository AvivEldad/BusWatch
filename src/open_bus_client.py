"""
Open Bus API client.

Responsible for retrieving, filtering and validating
GTFS and SIRI data from the Open Bus Stride API.

Handles HTTP requests, pagination, route selection,
ride matching and stop identification.
"""

import requests
from datetime import date, datetime, timedelta, timezone
from typing import Any

BASE_URL = "https://open-bus-stride-api.hasadna.org.il"

Record = dict[str, Any]


def _normalize_timestamps(records: list[Record], *fields: str) -> list[Record]:
    """Decode timestamp fields at the API boundary, preserving nulls.

    Reject naive timestamps rather than interpreting them in the host timezone.
    Return new records so the raw JSON payload is not modified.
    """
    if not isinstance(records, list):
        raise ValueError("Unexpected API response")
    normalized = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Unexpected API record")
        item = record.copy()
        for field in fields:
            value = item.get(field)
            if value is None:
                continue
            try:
                timestamp = datetime.fromisoformat(value)
                if timestamp.utcoffset() is None:
                    raise ValueError("timezone offset required")
            except (TypeError, ValueError) as error:
                raise ValueError(f"Invalid API timestamp for {field}: {value!r}") from error
            item[field] = timestamp.astimezone(timezone.utc)
        normalized.append(item)
    return normalized


# Send a GET request to the specified API endpoint
# with the provided parameters and return the decoded JSON response.
# Raise an exception if the HTTP request fails.
def get_data(endpoint: str, params: Record) -> Any:
    response = requests.get(
        f"{BASE_URL}{endpoint}",
        params=params,
        timeout=30
    )

    response.raise_for_status()

    return response.json()

# Retrieve all GTFS routes matching the given line number
# on a specific date, including different operators,
# directions and route alternatives.
def get_routes(line_number: str, ride_date: date) -> list[Record]:
    endpoint = "/gtfs_routes/list"

    params = {
        "route_short_name": line_number,
        "date_from": ride_date.isoformat(),
        "date_to": ride_date.isoformat(),
        "limit": 100
    }

    return get_all_data(endpoint, params)

# Find exactly one GTFS route matching the line number,
# date, operator, direction and route alternative.
# Raise an exception if no unique match exists.
def find_route(line_number: str, ride_date: date, operator_ref: int,
               direction: str, alternative: str) -> Record:
    routes = get_routes(line_number, ride_date)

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

# Retrieve the scheduled GTFS rides for a specific route ID
def get_scheduled_rides(route_id: int) -> list[Record]:
    endpoint = "/gtfs_rides/list"

    params = {
        "gtfs_route_id": route_id,
        "limit": 1000
    }

    return _normalize_timestamps(get_data(endpoint, params), "start_time")

# Find exactly one scheduled ride for the given route ID
# and scheduled departure timestamp.
# Raise an exception if no unique match exists.
def find_scheduled_ride(route_id: int, departure_time: datetime) -> Record:
    rides = get_scheduled_rides(route_id)

    matching_rides = [
        ride for ride in rides
        if ride.get("start_time") is not None
        and ride["start_time"] == departure_time
    ]

    if len(matching_rides) == 0:
        raise ValueError("No matching scheduled ride found")

    if len(matching_rides) > 1:
        raise ValueError("Multiple matching scheduled rides found")

    return matching_rides[0]

# Retrieve scheduled GTFS stop records for a specific ride.
# If a stop code is provided, filter the results by that stop.
# Otherwise, retrieve the ride's stops, up to 100 results.
def get_scheduled_ride_stops(ride_id: int, stop_code: int | None = None) -> list[Record]:
    endpoint = "/gtfs_ride_stops/list"

    params = {
        "gtfs_ride_ids": str(ride_id),
        "limit": 100
    }

    if stop_code is not None:
        params["gtfs_stop__code"] = stop_code

    return _normalize_timestamps(get_data(endpoint, params), "arrival_time", "departure_time")

# Find exactly one scheduled stop for the given ride and stop code.
# Validate that the scheduled arrival time exists.
# Return the complete stop record.
def find_scheduled_stop(ride_id: int, stop_code: int) -> Record:
    stops = get_scheduled_ride_stops(ride_id, stop_code)

    if len(stops) == 0:
        raise ValueError("No matching stop found")

    if len(stops) > 1:
        raise ValueError("Multiple matching stops found")

    stop = stops[0]

    if stop["arrival_time"] is None:
        raise ValueError("Scheduled arrival time is missing")

    return stop

# Retrieve reported SIRI rides matching the given line reference
# and operator reference, within a five-minute window
# before and after the scheduled departure time.
def get_siri_rides(line_ref: int, operator_ref: int, departure_time: datetime) -> list[Record]:
    endpoint = "/siri_rides/list"

    target_time = departure_time.astimezone(timezone.utc)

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

    return _normalize_timestamps(get_data(endpoint, params), "scheduled_start_time")

# Find the SIRI ride corresponding to the scheduled GTFS ride
# by matching the scheduled departure timestamp.
# Validate the GTFS ride ID when the SIRI record provides one.
def find_siri_ride(line_ref: int, operator_ref: int, scheduled_ride: Record) -> Record:
    departure_time = scheduled_ride["start_time"]

    siri_rides = get_siri_rides(
        line_ref,
        operator_ref,
        departure_time
    )

    matching_rides = [
        ride for ride in siri_rides
        if ride.get("scheduled_start_time") == departure_time
    ]

    if len(matching_rides) == 0:
        raise ValueError("No matching SIRI ride found")

    if len(matching_rides) > 1:
        raise ValueError("Multiple matching SIRI rides found")

    siri_ride = matching_rides[0]

    linked_id = siri_ride.get("gtfs_ride_id")

    # here we are testing that the id is a match
    if linked_id is not None:
        if linked_id != scheduled_ride["id"]:
            raise ValueError("GTFS ride ID mismatch")

    return siri_ride

# Retrieve all records from a paginated API endpoint
# by repeatedly requesting pages of 100 records.
# Continue until a page contains fewer than 100 records.
# Return all collected records as a single list.
def get_all_data(endpoint: str, params: Record) -> list[Record]:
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

# Retrieve all SIRI stop records associated with a specific SIRI ride, using pagination.
def get_siri_ride_stops(siri_ride_id: int) -> list[Record]:
    return get_all_data(
        "/siri_ride_stops/list",
        {
            "siri_ride_ids": str(siri_ride_id)
        }
    )

# Find exactly one SIRI stop record matching the given
# SIRI ride ID and stop code.
# Raise an exception if the stop is missing or ambiguous.
def find_siri_stop(siri_ride_id: int, stop_code: int) -> Record:
    stops = get_siri_ride_stops(siri_ride_id)

    matching_stops = [
        stop for stop in stops
        if str(stop["siri_stop__code"]) == str(stop_code)
    ]

    if len(matching_stops) != 1:
        raise ValueError("Missing or ambiguous SIRI stop")

    return matching_stops[0]

# Retrieve all reported vehicle location records
# associated with a specific SIRI ride, using pagination.
# These records can be used to estimate arrival times at stops.
def get_vehicle_locations(siri_ride_id: int) -> list[Record]:
    return _normalize_timestamps(
        get_all_data("/siri_vehicle_locations/list", {"siri_rides__ids": str(siri_ride_id)}),
        "recorded_at_time",
    )
