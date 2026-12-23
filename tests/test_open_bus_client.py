"""Unit tests for selecting the correct bus records and paging API results."""

import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch, call

from src.open_bus_client import (
    find_route,
    find_scheduled_stop,
    find_siri_ride,
    find_siri_stop,
    get_all_data,
)


class TestOpenBusClient(unittest.TestCase):
    @patch("src.open_bus_client.get_routes")
    def test_find_route_requires_matching_operator_direction_and_alternative(self, get_routes):
        route = {"id": 10, "operator_ref": 18, "route_direction": 2, "route_alternative": 0}
        get_routes.return_value = [
            dict(route, id=11, operator_ref=99),
            dict(route, id=12, route_direction=1),
            dict(route, id=13, route_alternative=1),
            route,
        ]

        self.assertEqual(find_route("110", date(2026, 12, 1), 18, "2", "0"), route)

    @patch("src.open_bus_client.get_routes")
    def test_find_route_rejects_missing_or_ambiguous_matches(self, get_routes):
        route = {"id": 10, "operator_ref": 18, "route_direction": 2, "route_alternative": 0}
        for routes in ([], [route, dict(route, id=11)]):
            with self.subTest(routes=routes):
                get_routes.return_value = routes
                with self.assertRaises(ValueError):
                    find_route("110", date(2026, 12, 1), 18, "2", "0")

    @patch("src.open_bus_client.get_scheduled_ride_stops")
    def test_find_scheduled_stop_rejects_missing_ambiguous_or_untimed_stop(self, get_stops):
        stop = {"arrival_time": datetime.fromisoformat("2026-12-01T13:07:28+00:00")}
        for stops in ([], [stop, stop], [{"arrival_time": None}]):
            with self.subTest(stops=stops):
                get_stops.return_value = stops
                with self.assertRaises(ValueError):
                    find_scheduled_stop(21, 102)

    @patch("src.open_bus_client.get_data")
    def test_find_siri_ride_matches_departure_across_timezones(self, get_rides):
        scheduled = {"id": 21, "start_time": datetime.fromisoformat("2026-12-01T13:05:00+00:00")}
        matching = {
            "id": 30, "gtfs_ride_id": 21,
            "scheduled_start_time": "2026-12-01T15:05:00+02:00",
        }
        get_rides.return_value = [
            dict(matching, id=31, scheduled_start_time="2026-12-01T13:06:00+00:00"),
            matching,
        ]

        result = find_siri_ride(11177, 18, scheduled)
        self.assertEqual(result["id"], matching["id"])
        self.assertEqual(result["scheduled_start_time"], scheduled["start_time"])
        self.assertIs(result["scheduled_start_time"].tzinfo, timezone.utc)
        self.assertEqual(matching["scheduled_start_time"], "2026-12-01T15:05:00+02:00")

    @patch("src.open_bus_client.get_siri_rides")
    def test_find_siri_ride_rejects_wrong_gtfs_link(self, get_rides):
        scheduled = {"id": 21, "start_time": datetime.fromisoformat("2026-12-01T13:05:00+00:00")}
        get_rides.return_value = [
            {"id": 30, "gtfs_ride_id": 22, "scheduled_start_time": scheduled["start_time"]},
        ]

        with self.assertRaisesRegex(ValueError, "GTFS ride ID mismatch"):
            find_siri_ride(11177, 18, scheduled)

    @patch("src.open_bus_client.get_siri_ride_stops")
    def test_find_siri_stop_rejects_missing_or_ambiguous_matches(self, get_stops):
        stop = {"id": 40, "siri_stop__code": "102"}
        for stops in ([], [stop, dict(stop, id=41)], [dict(stop, siri_stop__code="103")]):
            with self.subTest(stops=stops):
                get_stops.return_value = stops
                with self.assertRaises(ValueError):
                    find_siri_stop(30, 102)

    @patch("src.open_bus_client.get_data")
    def test_get_all_data_fetches_every_page(self, get_data):
        first_page = [{"id": i} for i in range(100)]
        second_page = [{"id": 100}]
        get_data.side_effect = [first_page, second_page]
        params = {"siri_ride_ids": "30"}

        self.assertEqual(get_all_data("/example", params), first_page + second_page)
        self.assertEqual(params, {"siri_ride_ids": "30"})
        self.assertEqual(
            get_data.call_args_list,
            [
                call("/example", {"siri_ride_ids": "30", "limit": 100, "offset": 0, "order_by": "id asc"}),
                call("/example", {"siri_ride_ids": "30", "limit": 100, "offset": 100, "order_by": "id asc"}),
            ],
        )

    @patch("src.open_bus_client.get_data", return_value={"error": "unexpected response"})
    def test_get_all_data_rejects_unexpected_response(self, get_data):
        with self.assertRaises(ValueError):
            get_all_data("/example", {})


if __name__ == "__main__":
    unittest.main()
