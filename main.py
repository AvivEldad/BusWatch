import argparse
import sys
import tomllib
from pathlib import Path
import logging
import json
import requests

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.open_bus_client import (
    find_route,
    get_scheduled_rides
)

from src.ride_analyzer import analyze_ride
from src.cli_validation import non_empty_text


ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


def analyze_day(
    line_number,
    operator_ref,
    direction,
    alternative,
    stop_code,
    ride_date,
    departure_times=None,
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
    start_date,
    end_date,
    *,
    line_number,
    operator_ref,
    direction,
    alternative,
    stop_code,
    departure_times=None,
):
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

def format_result(result):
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



def parse_date(value):
    """Parse a calendar date in strict YYYY-MM-DD format."""
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Use a date in YYYY-MM-DD format")

    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Use a date in YYYY-MM-DD format")
    return parsed


def parse_departure_time(value):
    """Validate an Israel-local departure time in 24-hour HH:MM format."""
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError:
        raise argparse.ArgumentTypeError("Use a departure time in HH:MM format")

    if parsed.strftime("%H:%M") != value:
        raise argparse.ArgumentTypeError("Use a departure time in HH:MM format")
    return parsed.time()


def positive_int(value):
    if not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError("Expected a positive integer")
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Expected a positive integer")

    if number <= 0:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return number


CONFIG_PATH = Path(__file__).with_name("config.toml")


def config_arguments(path):
    """Convert TOML settings to options so both inputs share CLI validation."""
    with path.open("rb") as stream:
        config = tomllib.load(stream)

    options = []
    for key, value in config.items():
        if key == "departure_times":
            if not isinstance(value, list) or not value:
                raise ValueError("departure_times must be a non-empty array")
            options.extend(f"--departure-time={item}" for item in value)
        elif key == "all_departures":
            if not isinstance(value, bool):
                raise ValueError("all_departures must be true or false")
            if value:
                options.append("--all-departures")
        elif key in {"line", "operator_ref", "direction", "alternative",
                     "stop_code", "start_date", "end_date"}:
            if type(value) not in (str, int, date):
                raise ValueError(f"Invalid value for {key}")
            options.append(f"--{key.replace('_', '-')}={value}")
        else:
            raise ValueError(f"Unknown setting: {key}")
    return options


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Analyze historical bus arrivals at a selected stop.",
        epilog="Run without arguments to use config.toml beside main.py.",
    )
    parser.add_argument("--line", dest="line_number", type=non_empty_text, required=True,
                        help="Public bus line number, e.g. 110")
    parser.add_argument("--operator-ref", type=positive_int, required=True,
                        help="Open Bus operator reference")
    parser.add_argument("--direction", type=non_empty_text, required=True, help="GTFS route direction")
    parser.add_argument("--alternative", type=non_empty_text, required=True, help="GTFS route alternative")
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

    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        try:
            argv = config_arguments(CONFIG_PATH)
        except (OSError, ValueError) as error:
            parser.error(f"{CONFIG_PATH}: {error}")
    args = parser.parse_args(argv)
    if args.end_date is None:
        args.end_date = args.start_date
    if args.start_date > args.end_date:
        parser.error("--end-date must be on or after --start-date")
    return args


def main(argv=None):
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
