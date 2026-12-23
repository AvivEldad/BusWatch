"""
Arrival estimation and delay calculation module.

Processes SIRI vehicle location records to estimate
when a bus arrived at a specific stop.

Uses the nearest valid GPS report as the preferred
estimation method, with the first stop association
as a fallback.

Calculates the delay between the scheduled and
estimated arrival times.
"""

from datetime import datetime
from typing import Any, TypedDict


class ArrivalEstimate(TypedDict):
    arrival: datetime | None
    method: str
    first_association: datetime | None
    nearest_arrival: datetime | None

# Estimate when the bus reached the station
def estimate_arrival(siri_stop: dict[str, Any], locations: list[dict[str, Any]],
                     max_distance: float = 50) -> ArrivalEstimate:
    stop_id = siri_stop["id"]

    matching_locations = [
        location for location in locations
        if location["siri_ride_stop_id"] == stop_id
        and location.get("recorded_at_time")
    ]

    first_association = min(
        (
            location["recorded_at_time"]
            for location in matching_locations
        ),
        default=None
    )

    nearest_id = siri_stop.get(
        "nearest_siri_vehicle_location_id"
    )

    nearest_location = next(
        (
            location for location in matching_locations
            if location["id"] == nearest_id
        ),
        None
    )

    nearest_arrival = None

    if nearest_location is not None:
        distance = nearest_location.get(
            "distance_from_siri_ride_stop_meters"
        )

        if distance is not None and 0 <= distance <= max_distance:
            nearest_arrival = nearest_location["recorded_at_time"]

    if nearest_arrival is not None:
        arrival = nearest_arrival
        method = "nearest_gps"

    elif first_association is not None:
        arrival = first_association
        method = "first_association"

    else:
        arrival = None
        method = "unavailable"

    return {
        "arrival": arrival,
        "method": method,
        "first_association": first_association,
        "nearest_arrival": nearest_arrival
    }


def calculate_delay(scheduled_arrival: datetime, estimated_arrival: datetime | None) -> int | None:
    if estimated_arrival is None:
        return None

    return int(
        (estimated_arrival - scheduled_arrival).total_seconds()
    )
