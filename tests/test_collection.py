"""Offline integration tests for the BusWatch collection pipeline."""

import unittest
from datetime import date, datetime, time, timezone
from unittest.mock import patch

import requests

# Importing main also checks that its dependencies can be imported.
from main import analyze_day, analyze_period, format_result


class TestCollection(unittest.TestCase):
    def setUp(self):
        self.filters = {
            "line_number": "110",
            "operator_ref": 18,
            "direction": "2",
            "alternative": "0",
            "stop_code": 102,
            "departure_times": [time(15, 5)],
        }
        # Synthetic API responses for a winter day (Israel is UTC+2).
        self.responses = {
            "/gtfs_routes/list": [
                {
                    "id": 10,
                    "route_short_name": "110",
                    "operator_ref": 18,
                    "route_direction": "2",
                    "route_alternative": "0",
                    "line_ref": 11177,
                },
            ],
            "/gtfs_rides/list": [
                {"id": 20, "start_time": "2026-12-01T12:00:00+00:00"},
                {"id": 21, "start_time": "2026-12-01T13:05:00+00:00"},
                {"id": 22, "start_time": None},
            ],
            "/gtfs_ride_stops/list": [
                {"arrival_time": "2026-12-01T13:07:28+00:00"},
            ],
            "/siri_rides/list": [
                {
                    "id": 30,
                    "gtfs_ride_id": 21,
                    "scheduled_start_time": "2026-12-01T13:05:00+00:00",
                },
            ],
            "/siri_ride_stops/list": [
                {"id": 40, "siri_stop__code": "102",
                 "nearest_siri_vehicle_location_id": 51},
            ],
            "/siri_vehicle_locations/list": [
                {
                    "id": 50,
                    "siri_ride_stop_id": 40,
                    "recorded_at_time": "2026-12-01T13:08:00+00:00",
                    "distance_from_siri_ride_stop_meters": 100,
                },
                {
                    "id": 51,
                    "siri_ride_stop_id": 40,
                    "recorded_at_time": "2026-12-01T13:08:19+00:00",
                    "distance_from_siri_ride_stop_meters": 10,
                },
            ],
        }
        # Mock the API boundary, not the analysis functions.
        api = patch("src.open_bus_client.get_data", side_effect=self.api_response)
        self.mock_api = api.start()
        self.addCleanup(api.stop)

    def api_response(self, endpoint, params):
        response = self.responses[endpoint]
        if isinstance(response, Exception):
            raise response
        return response

    def test_analyze_day_selects_local_departure_and_estimates_delay(self):
        results = analyze_day(ride_date=date(2026, 12, 1), **self.filters)

        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result["gtfs_ride_id"], 21)
        self.assertEqual(result["siri_ride_id"], 30)
        self.assertEqual(result["stop_code"], 102)
        self.assertEqual(result["status"], "estimated")
        self.assertEqual(result["method"], "nearest_gps")
        self.assertEqual(result["delay_seconds"], 51)
        for field in ("scheduled_departure", "scheduled_arrival", "estimated_arrival",
                      "first_association", "nearest_arrival"):
            self.assertIs(result[field].tzinfo, timezone.utc)
        self.assertEqual(
            result["estimated_arrival"],
            datetime.fromisoformat("2026-12-01T13:08:19+00:00"),
        )
        self.mock_api.assert_any_call(
            "/gtfs_ride_stops/list",
            {"gtfs_ride_ids": "21", "gtfs_stop__code": 102, "limit": 100},
        )

    def test_missing_departure_does_not_request_siri_data(self):
        self.filters["departure_times"] = [time(16)]
        with self.assertLogs(level="WARNING") as logs:
            results = analyze_day(ride_date=date(2026, 12, 1), **self.filters)

        self.assertEqual(results, [])
        self.assertIn("16:00", " ".join(logs.output))
        endpoints_called = [call.args[0] for call in self.mock_api.call_args_list]
        self.assertEqual(endpoints_called, ["/gtfs_routes/list", "/gtfs_rides/list"])

    def test_no_vehicle_reports_do_not_produce_a_delay(self):
        self.responses["/siri_vehicle_locations/list"] = []
        result, = analyze_day(ride_date=date(2026, 12, 1), **self.filters)

        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["method"], "unavailable")
        self.assertIsNone(result["estimated_arrival"])
        self.assertIsNone(result["delay_seconds"])

    def test_ride_level_timeout_preserves_scheduled_data(self):
        self.responses["/siri_vehicle_locations/list"] = requests.Timeout("timeout")
        with self.assertLogs(level="WARNING"):
            result, = analyze_day(ride_date=date(2026, 12, 1), **self.filters)

        self.assertEqual(result["status"], "api_error")
        self.assertEqual(result["scheduled_arrival"], datetime.fromisoformat("2026-12-01T13:07:28+00:00"))
        self.assertIsNone(result["delay_seconds"])
        self.assertIn("timeout", result["error"])

    def test_no_matching_siri_ride_is_not_reported_as_zero_delay(self):
        self.responses["/siri_rides/list"] = []
        with self.assertLogs(level="WARNING"):
            result, = analyze_day(ride_date=date(2026, 12, 1), **self.filters)

        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["delay_seconds"])

    def test_period_continues_if_one_day_is_unavailable(self):
        # Keep the real day/period orchestration; fail the first route request.
        def fail_first_date(endpoint, params):
            if endpoint == "/gtfs_routes/list" and params["date_from"] == "2026-11-30":
                raise requests.Timeout("first day unavailable")
            return self.api_response(endpoint, params)

        self.mock_api.side_effect = fail_first_date
        with self.assertLogs(level="WARNING"):
            results = analyze_period(date(2026, 11, 30), date(2026, 12, 1), **self.filters)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["date"], date(2026, 11, 30))
        self.assertEqual(results[0]["status"], "day_unavailable")
        self.assertEqual(results[1]["status"], "estimated")
        self.assertEqual(results[1]["gtfs_ride_id"], 21)

    def test_invalid_date_range_is_rejected_without_api_calls(self):
        with self.assertRaises(ValueError):
            analyze_period(date(2026, 12, 2), date(2026, 12, 1), **self.filters)

        self.mock_api.assert_not_called()

    def test_format_result_converts_to_israel_time_without_mutating_input(self):
        for utc_time, expected in [
            ("2026-12-01T13:08:19+00:00", "2026-12-01T15:08:19+02:00"),
            ("2026-07-01T12:08:19+00:00", "2026-07-01T15:08:19+03:00"),
        ]:
            with self.subTest(utc_time=utc_time):
                original = {
                    "scheduled_arrival": datetime.fromisoformat(utc_time),
                    "estimated_arrival": datetime.fromisoformat(utc_time),
                    "nearest_arrival": None,
                    "delay_seconds": 0,
                }
                formatted = format_result(original)

                self.assertEqual(formatted["scheduled_arrival"], expected)
                self.assertEqual(formatted["estimated_arrival"], expected)
                self.assertIsNone(formatted["nearest_arrival"])
                self.assertEqual(formatted["delay_seconds"], 0)
                self.assertEqual(original["scheduled_arrival"], datetime.fromisoformat(utc_time))
                self.assertIsInstance(original["estimated_arrival"], datetime)


if __name__ == "__main__":
    unittest.main()
