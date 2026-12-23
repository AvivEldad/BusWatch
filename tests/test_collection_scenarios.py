"""Exercise the collector with different synthetic routes at the HTTP boundary."""

import unittest
from datetime import date, datetime, time, timedelta
from unittest.mock import Mock, patch

import requests

from main import analyze_day
from src.open_bus_client import get_data


class TestCollectionScenarios(unittest.TestCase):
    def test_collects_different_lines_stops_and_departures(self):
        # Inputs are independent of the expected delay. Route and stop IDs
        # deliberately differ so hardcoded production arguments cannot pass.
        scenarios = [
            {
                "name": "late winter ride", "line": "110", "operator": 18,
                "direction": "2", "alternative": "0", "stop": 102,
                "route_id": 10, "line_ref": 11177, "ride_id": 21,
                "siri_id": 30, "siri_stop_id": 40, "location_id": 51,
                "date": "2026-12-01", "departure": "15:05",
                "start": "2026-12-01T13:05:00+00:00",
                "scheduled": "2026-12-01T13:07:28+00:00",
                "observed": "2026-12-01T13:08:19+00:00", "delay": 51,
            },
            {
                "name": "early summer ride", "line": "480", "operator": 3,
                "direction": "1", "alternative": "2", "stop": 250,
                "route_id": 110, "line_ref": 22222, "ride_id": 121,
                "siri_id": 130, "siri_stop_id": 140, "location_id": 151,
                "date": "2026-07-01", "departure": "08:00",
                "start": "2026-07-01T05:00:00+00:00",
                "scheduled": "2026-07-01T05:10:00+00:00",
                "observed": "2026-07-01T05:08:00+00:00", "delay": -120,
            },
            {
                "name": "on-time ride", "line": "18", "operator": 7,
                "direction": "1", "alternative": "0", "stop": 350,
                "route_id": 210, "line_ref": 33333, "ride_id": 221,
                "siri_id": 230, "siri_stop_id": 240, "location_id": 251,
                "date": "2026-10-01", "departure": "12:00",
                "start": "2026-10-01T09:00:00+00:00",
                "scheduled": "2026-10-01T09:10:00+00:00",
                "observed": "2026-10-01T09:10:00+00:00", "delay": 0,
            },
            {
                "name": "ride arriving after local midnight", "line": "50",
                "operator": 9, "direction": "2", "alternative": "1", "stop": 710,
                "route_id": 310, "line_ref": 44444, "ride_id": 321,
                "siri_id": 330, "siri_stop_id": 340, "location_id": 351,
                "date": "2026-11-30", "departure": "23:52",
                "start": "2026-11-30T21:52:00+00:00",
                "scheduled": "2026-11-30T21:58:00+00:00",
                "observed": "2026-11-30T22:03:00+00:00", "delay": 300,
            },
        ]

        for scenario in scenarios:
            with self.subTest(scenario=scenario["name"]):
                self.check_scenario(scenario)

    def check_scenario(self, s):
        start = datetime.fromisoformat(s["start"])
        observed = datetime.fromisoformat(s["observed"])
        route = {
            "id": s["route_id"],
            "route_short_name": s["line"],
            "operator_ref": s["operator"],
            "route_direction": s["direction"],
            "route_alternative": s["alternative"],
            "line_ref": s["line_ref"],
        }
        ride = {"id": s["ride_id"], "start_time": s["start"]}
        siri = {
            "id": s["siri_id"], "gtfs_ride_id": s["ride_id"],
            "scheduled_start_time": s["start"],
        }
        stop = {
            "id": s["siri_stop_id"], "siri_stop__code": str(s["stop"]),
            "nearest_siri_vehicle_location_id": s["location_id"],
        }
        gps = {
            "id": s["location_id"],
            "siri_ride_stop_id": s["siri_stop_id"],
            "recorded_at_time": s["observed"],
            "distance_from_siri_ride_stop_meters": 10,
        }

        # Each endpoint returns raw synthetic records (not our computed delay).
        # Decoys ensure the analysis chooses the correct records, not the first
        # record returned by the server.
        payloads = {
            "/gtfs_routes/list": [
                dict(route, id=s["route_id"] + 1, operator_ref=99),
                dict(route, id=s["route_id"] + 2, route_direction="9"),
                dict(route, id=s["route_id"] + 3, route_alternative="9"),
                route,
            ],
            "/gtfs_rides/list": [
                dict(ride, id=s["ride_id"] + 1,
                     start_time=(start + timedelta(minutes=15)).isoformat()),
                ride,
            ],
            "/gtfs_ride_stops/list": [{"arrival_time": s["scheduled"]}],
            "/siri_rides/list": [
                dict(siri, id=s["siri_id"] + 1,
                     scheduled_start_time=(start + timedelta(minutes=1)).isoformat()),
                siri,
            ],
            "/siri_ride_stops/list": [
                dict(stop, id=s["siri_stop_id"] + 1,
                     siri_stop__code=str(s["stop"] + 1),
                     nearest_siri_vehicle_location_id=s["location_id"] + 1),
                stop,
            ],
            "/siri_vehicle_locations/list": [
                dict(gps, id=s["location_id"] + 1,
                     siri_ride_stop_id=s["siri_stop_id"] + 1,
                     recorded_at_time=(observed - timedelta(minutes=5)).isoformat()),
                # Earlier association with the right stop is not the closest
                # valid location: we must choose the nearest GPS record.
                dict(gps, id=s["location_id"] + 2,
                     recorded_at_time=(observed - timedelta(seconds=20)).isoformat(),
                     distance_from_siri_ride_stop_meters=40),
                gps,
            ],
        }

        # Check the critical request parameters at the actual requests.get
        # boundary. A wrong route, date, ride or stop must not get a valid fixture.
        expected_params = {
            "/gtfs_routes/list": {
                "route_short_name": s["line"], "date_from": s["date"],
                "date_to": s["date"], "offset": 0,
            },
            "/gtfs_rides/list": {"gtfs_route_id": s["route_id"]},
            "/gtfs_ride_stops/list": {
                "gtfs_ride_ids": str(s["ride_id"]), "gtfs_stop__code": s["stop"],
            },
            "/siri_rides/list": {
                "siri_route__line_refs": str(s["line_ref"]),
                "siri_route__operator_refs": str(s["operator"]),
                "scheduled_start_time_from": (start - timedelta(minutes=5)).isoformat(),
                "scheduled_start_time_to": (start + timedelta(minutes=5)).isoformat(),
            },
            "/siri_ride_stops/list": {"siri_ride_ids": str(s["siri_id"]), "offset": 0},
            "/siri_vehicle_locations/list": {
                "siri_rides__ids": str(s["siri_id"]), "offset": 0,
            },
        }

        def fake_get(url, *, params, timeout):
            base_url = "https://open-bus-stride-api.hasadna.org.il"
            self.assertTrue(url.startswith(base_url + "/"))
            endpoint = url[len(base_url):]
            self.assertIn(endpoint, payloads)
            for key, value in expected_params[endpoint].items():
                self.assertEqual(params.get(key), value, f"{endpoint}: {key}")
            self.assertGreater(timeout, 0)
            response = Mock()
            response.json.return_value = payloads[endpoint]
            return response

        with patch("src.open_bus_client.requests.get", side_effect=fake_get) as http:
            results = analyze_day(
                line_number=s["line"], operator_ref=s["operator"],
                direction=s["direction"], alternative=s["alternative"],
                stop_code=s["stop"], ride_date=date.fromisoformat(s["date"]),
                departure_times=[time.fromisoformat(s["departure"])],
            )

        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result["line_number"], s["line"])
        self.assertEqual(result["operator_ref"], s["operator"])
        self.assertEqual(result["line_ref"], s["line_ref"])
        self.assertEqual(result["gtfs_ride_id"], s["ride_id"])
        self.assertEqual(result["siri_ride_id"], s["siri_id"])
        self.assertEqual(result["stop_code"], s["stop"])
        self.assertEqual(result["scheduled_departure"], start)
        self.assertEqual(result["scheduled_arrival"], datetime.fromisoformat(s["scheduled"]))
        self.assertEqual(result["estimated_arrival"], observed)
        self.assertEqual(result["delay_seconds"], s["delay"])
        self.assertEqual(result["method"], "nearest_gps")
        self.assertEqual(result["status"], "estimated")
        called_endpoints = {call.args[0].split(".il", 1)[1] for call in http.call_args_list}
        self.assertEqual(called_endpoints, set(expected_params))

    @patch("src.open_bus_client.requests.get")
    def test_http_error_is_not_parsed_as_valid_data(self, http):
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError("503 unavailable")
        http.return_value = response

        with self.assertRaises(requests.HTTPError):
            get_data("/gtfs_routes/list", {"route_short_name": "88"})

        response.raise_for_status.assert_called_once()
        response.json.assert_not_called()


if __name__ == "__main__":
    unittest.main()
