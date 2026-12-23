"""Regression tests for typed calendar values and UTC API timestamps."""

import unittest
from datetime import date, datetime, time, timezone
from unittest.mock import patch

from main import format_result, parse_date, parse_departure_time
from src.open_bus_client import (
    find_scheduled_ride,
    get_scheduled_rides,
    get_scheduled_ride_stops,
    get_siri_rides,
    get_vehicle_locations,
)


class TestDateTimeBoundary(unittest.TestCase):
    def test_cli_calendar_values_are_typed(self):
        self.assertEqual(parse_date("2024-02-29"), date(2024, 2, 29))
        self.assertEqual(parse_departure_time("00:00"), time(0))
        self.assertEqual(parse_departure_time("23:59"), time(23, 59))

    @patch("src.open_bus_client.get_data")
    def test_scheduled_ride_timestamps_support_z_offsets_and_nulls(self, get_data):
        raw = [
            {"id": 1, "start_time": "2026-07-01T08:00:00+03:00"},
            {"id": 2, "start_time": "2026-07-01T06:00:00Z"},
            {"id": 3, "start_time": None},
        ]
        get_data.return_value = raw
        rides = get_scheduled_rides(20)
        self.assertEqual(rides[0]["start_time"], datetime(2026, 7, 1, 5, tzinfo=timezone.utc))
        self.assertEqual(rides[1]["start_time"], datetime(2026, 7, 1, 6, tzinfo=timezone.utc))
        self.assertIs(rides[0]["start_time"].tzinfo, timezone.utc)
        self.assertIsNone(rides[2]["start_time"])
        self.assertEqual(raw[0]["start_time"], "2026-07-01T08:00:00+03:00")
        self.assertEqual(find_scheduled_ride(20, rides[1]["start_time"])["id"], 2)

    @patch("src.open_bus_client.get_data")
    def test_invalid_api_timestamps_are_not_treated_as_local_time(self, get_data):
        for value in ("2026-07-01T08:00:00", "not-a-date", 123, ""):
            with self.subTest(value=value):
                get_data.return_value = [{"id": 1, "start_time": value}]
                with self.assertRaisesRegex(ValueError, "Invalid API timestamp for start_time"):
                    get_scheduled_rides(20)

    @patch("src.open_bus_client.get_data")
    def test_scheduled_stop_normalizes_arrival_and_departure(self, get_data):
        get_data.return_value = [{
            "arrival_time": "2026-12-01T15:07:00+02:00",
            "departure_time": "2026-12-01T15:08:00+02:00",
        }]
        stop, = get_scheduled_ride_stops(20, 100)
        self.assertEqual(stop["arrival_time"], datetime(2026, 12, 1, 13, 7, tzinfo=timezone.utc))
        self.assertEqual(stop["departure_time"], datetime(2026, 12, 1, 13, 8, tzinfo=timezone.utc))
        self.assertIs(stop["arrival_time"].tzinfo, timezone.utc)

    @patch("src.open_bus_client.get_data")
    def test_siri_query_serializes_utc_window(self, get_data):
        get_data.return_value = []
        get_siri_rides(99, 10, datetime.fromisoformat("2026-12-01T15:05:00+02:00"))
        params = get_data.call_args.args[1]
        self.assertEqual(params["scheduled_start_time_from"], "2026-12-01T13:00:00+00:00")
        self.assertEqual(params["scheduled_start_time_to"], "2026-12-01T13:10:00+00:00")

    @patch("src.open_bus_client.get_all_data")
    def test_vehicle_records_normalize_offsets(self, get_all_data):
        get_all_data.return_value = [
            {"id": 1, "recorded_at_time": "2026-12-01T15:08:19+02:00"},
            {"id": 2, "recorded_at_time": None},
        ]
        locations = get_vehicle_locations(30)
        self.assertEqual(locations[0]["recorded_at_time"],
                         datetime(2026, 12, 1, 13, 8, 19, tzinfo=timezone.utc))
        self.assertIs(locations[0]["recorded_at_time"].tzinfo, timezone.utc)
        self.assertIsNone(locations[1]["recorded_at_time"])

    def test_format_result_serializes_typed_date_and_all_timestamps(self):
        result = {
            "date": date(2026, 11, 30),
            "scheduled_departure": datetime(2026, 11, 30, 21, 52, tzinfo=timezone.utc),
            "estimated_arrival": datetime(2026, 11, 30, 22, 3, tzinfo=timezone.utc),
            "first_association": None,
            "status": "estimated",
        }
        formatted = format_result(result)
        self.assertEqual(formatted["date"], "2026-11-30")
        self.assertEqual(formatted["scheduled_departure"], "2026-11-30T23:52:00+02:00")
        self.assertEqual(formatted["estimated_arrival"], "2026-12-01T00:03:00+02:00")
        self.assertIsNone(formatted["first_association"])
        self.assertEqual(formatted["status"], "estimated")
        self.assertIs(result["estimated_arrival"].tzinfo, timezone.utc)

    def test_format_result_rejects_naive_timestamps(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            format_result({"estimated_arrival": datetime(2026, 12, 1, 13, 8)})


if __name__ == "__main__":
    unittest.main()
