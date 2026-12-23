"""
Ride analysis module.

Coordinates the analysis of a scheduled bus ride
at a specific stop.

Retrieves the required GTFS and SIRI data, invokes
the arrival estimator, calculates the delay,
handles errors and returns a structured result.
"""

import logging
import requests

from src.open_bus_client import (
    Record,
    find_scheduled_stop,
    find_siri_ride,
    find_siri_stop,
    get_vehicle_locations
)

from src.arrival_estimator import (
    estimate_arrival,
    calculate_delay
)

logger = logging.getLogger(__name__)


def analyze_ride(route: Record, ride: Record, stop_code: int) -> Record:
    result = {
        "line_number": route["route_short_name"],
        "operator_ref": route["operator_ref"],
        "line_ref": route["line_ref"],
        "gtfs_ride_id": ride["id"],
        "stop_code": stop_code,
        "scheduled_departure": ride["start_time"],
        "scheduled_arrival": None,
        "estimated_arrival": None,
        "delay_seconds": None,
        "method": None,
        "status": "pending"
    }

    try:
        scheduled_stop = find_scheduled_stop(
            ride["id"], stop_code
        )

        result["scheduled_arrival"] = scheduled_stop["arrival_time"]

        siri_ride = find_siri_ride(
            route["line_ref"],
            route["operator_ref"],
            ride
        )

        result["siri_ride_id"] = siri_ride["id"]

        siri_stop = find_siri_stop(
            siri_ride["id"], stop_code
        )

        locations = get_vehicle_locations(
            siri_ride["id"]
        )

        estimate = estimate_arrival(
            siri_stop, locations
        )

        result.update({
            "estimated_arrival": estimate["arrival"],
            "first_association": estimate["first_association"],
            "nearest_arrival": estimate["nearest_arrival"],
            "method": estimate["method"],
            "delay_seconds": calculate_delay(
                scheduled_stop["arrival_time"],
                estimate["arrival"]
            ),
            "status": (
                "estimated"
                if estimate["arrival"] is not None
                else "unavailable"
            )
        })

    except requests.RequestException as error:
        result["status"] = "api_error"
        result["error"] = str(error)

        logger.warning("API request failed: %s", error)

    except ValueError as error:
        result["status"] = "unavailable"
        result["error"] = str(error)

        logger.warning("Ride analysis incomplete: %s", error)

    return result
