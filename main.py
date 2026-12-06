import logging
import json
import requests

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from src.open_bus_client import (
    find_route,
    get_scheduled_rides
)

from src.ride_analyzer import analyze_ride


ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


def analyze_day(
    line_number,
    operator_ref,
    direction,
    alternative,
    stop_code,
    ride_date,
    departure_times=("14:00", "15:05")
):
    route = find_route(
        line_number,
        ride_date,
        operator_ref,
        direction,
        alternative
    )

    rides = get_scheduled_rides(route["id"])

    results = []
    available_times = set()

    for ride in rides:
        if not ride.get("start_time"):
            continue

        start_time = datetime.fromisoformat(
            ride["start_time"]
        ).astimezone(ISRAEL_TZ)

        local_time = start_time.strftime("%H:%M")
        available_times.add(local_time)

        if departure_times is not None:
            if local_time not in departure_times:
                continue

        result = analyze_ride(route, ride, stop_code)
        results.append(result)

    if departure_times is not None:
        missing_times = set(departure_times) - available_times

        for missing_time in sorted(missing_times):
            logging.warning(
                "No scheduled ride at %s on %s",
                missing_time,
                ride_date
            )

    return results


def analyze_period(start_date, end_date, **filters):
    current_date = date.fromisoformat(start_date)
    last_date = date.fromisoformat(end_date)

    if current_date > last_date:
        raise ValueError("Invalid date range")

    results = []

    while current_date <= last_date:
        logging.info("Processing %s", current_date)

        try:
            daily_results = analyze_day(
                ride_date=current_date.isoformat(),
                **filters
            )

            if not daily_results:
                logging.info("No matching scheduled rides")

            results.extend(daily_results)

        except (ValueError, requests.RequestException) as error:
            logging.warning(
                "Could not process %s: %s",
                current_date,
                error
            )

            results.append({
                "date": current_date.isoformat(),
                "status": "day_unavailable",
                "error": str(error)
            })

        current_date += timedelta(days=1)

    return results

def format_result(result):
    formatted = result.copy()

    time_fields = [
        "scheduled_departure",
        "scheduled_arrival",
        "estimated_arrival",
        "first_association",
        "nearest_arrival"
    ]

    for field in time_fields:
        value = formatted.get(field)

        if value is not None:
            if isinstance(value, str):
                value = datetime.fromisoformat(value)

            formatted[field] = (
                value.astimezone(ISRAEL_TZ).isoformat()
            )

    return formatted

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    results = analyze_period(
        start_date="2026-11-29",
        end_date="2026-12-01",
        line_number="110",
        operator_ref=18,
        direction="2",
        alternative="0",
        stop_code=102,
        departure_times=["14:00", "15:05"]
    )

    display_results = [
    format_result(result) for result in results
]

    print(json.dumps(display_results, indent=2, default=str))