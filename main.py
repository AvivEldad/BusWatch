import argparse
import logging
import json
import requests

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.open_bus_client import (
    find_route,
    get_scheduled_rides
)

from src.ride_analyzer import analyze_ride


ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


def analyze_day(
    line_number: str,
    operator_ref: int,
    direction: str,
    alternative: str,
    stop_code: int,
    ride_date: date,
    departure_times: Sequence[time] | None = None,
) -> list[dict[str, Any]]:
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

        start_time = ride["start_time"].astimezone(ISRAEL_TZ)
        local_time = start_time.time().replace(second=0, microsecond=0)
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
                missing_time.strftime("%H:%M"),
                ride_date
            )

    return results


def analyze_period(
    start_date: date,
    end_date: date,
    *,
    line_number: str,
    operator_ref: int,
    direction: str,
    alternative: str,
    stop_code: int,
    departure_times: Sequence[time] | None = None,
) -> list[dict[str, Any]]:
    current_date = start_date
    last_date = end_date

    if current_date > last_date:
        raise ValueError("Invalid date range")

    results = []

    while current_date <= last_date:
        logging.info("Processing %s", current_date)

        try:
            daily_results = analyze_day(
                ride_date=current_date,
                line_number=line_number,
                operator_ref=operator_ref,
                direction=direction,
                alternative=alternative,
                stop_code=stop_code,
                departure_times=departure_times,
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
                "date": current_date,
                "status": "day_unavailable",
                "error": str(error)
            })

        if current_date == last_date:
            break
        current_date += timedelta(days=1)

    return results

def format_result(result: dict[str, Any]) -> dict[str, Any]:
    """Serialize calendar values and render UTC timestamps in Israel time."""
    formatted = {}
    for key, value in result.items():
        if isinstance(value, datetime):
            if value.utcoffset() is None:
                raise ValueError(f"Expected a timezone-aware datetime for {key}")
            value = value.astimezone(ISRAEL_TZ).isoformat()
        elif isinstance(value, (date, time)):
            value = value.isoformat()
        formatted[key] = value
    return formatted



def parse_date(value: str) -> date:
    """Parse a calendar date in strict YYYY-MM-DD format."""
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Use a date in YYYY-MM-DD format")

    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Use a date in YYYY-MM-DD format")
    return parsed


def parse_departure_time(value: str) -> time:
    """Validate an Israel-local departure time in 24-hour HH:MM format."""
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError:
        raise argparse.ArgumentTypeError("Use a departure time in HH:MM format")

    if parsed.strftime("%H:%M") != value:
        raise argparse.ArgumentTypeError("Use a departure time in HH:MM format")
    return parsed.time()


def positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Expected a positive integer")

    if number <= 0:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return number


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze historical bus arrivals at a selected stop."
    )
    parser.add_argument("--line", dest="line_number", required=True,
                        help="Public bus line number, e.g. 110")
    parser.add_argument("--operator-ref", type=positive_int, required=True,
                        help="Open Bus operator reference")
    parser.add_argument("--direction", required=True, help="GTFS route direction")
    parser.add_argument("--alternative", required=True, help="GTFS route alternative")
    parser.add_argument("--stop-code", type=positive_int, required=True,
                        help="GTFS stop code")
    parser.add_argument("--start-date", type=parse_date, required=True,
                        help="First service date (YYYY-MM-DD)")
    parser.add_argument("--end-date", type=parse_date,
                        help="Last service date, inclusive (defaults to start date)")

    departures = parser.add_mutually_exclusive_group(required=True)
    departures.add_argument(
        "--departure-time", dest="departure_times", action="append",
        type=parse_departure_time,
        help="Scheduled departure from the route origin in Israel time (HH:MM); repeat for multiple",
    )
    departures.add_argument(
        "--all-departures", action="store_true",
        help="Analyze every scheduled departure for the selected route and dates",
    )

    args = parser.parse_args(argv)
    if args.end_date is None:
        args.end_date = args.start_date
    if args.start_date > args.end_date:
        parser.error("--end-date must be on or after --start-date")
    return args


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    results = analyze_period(
        start_date=args.start_date,
        end_date=args.end_date,
        line_number=args.line_number,
        operator_ref=args.operator_ref,
        direction=args.direction,
        alternative=args.alternative,
        stop_code=args.stop_code,
        departure_times=args.departure_times
    )

    display_results = [format_result(result) for result in results]
    print(json.dumps(display_results, indent=2))


if __name__ == "__main__":
    main()
