import unittest

from datetime import datetime

from src.arrival_estimator import estimate_arrival, calculate_delay


class TestArrivalEstimator(unittest.TestCase):

    def test_first_association(self):
        stop = {"id": 123, "nearest_siri_vehicle_location_id": None}

        locations = [
            {
                "id": 1,
                "siri_ride_stop_id": 123,
                "recorded_at_time": datetime.fromisoformat("2026-12-01T13:09:07+00:00"),
            },
            {
                "id": 2,
                "siri_ride_stop_id": 123,
                "recorded_at_time": datetime.fromisoformat("2026-12-01T13:08:19+00:00"),
            },
        ]

        result = estimate_arrival(stop, locations)

        self.assertEqual(result["method"], "first_association")

        self.assertEqual(
            result["arrival"], datetime.fromisoformat("2026-12-01T13:08:19+00:00")
        )

    def test_delay_calculation(self):
        scheduled = datetime.fromisoformat("2026-12-01T13:07:28+00:00")

        estimated = datetime.fromisoformat("2026-12-01T13:08:19+00:00")

        self.assertEqual(calculate_delay(scheduled, estimated), 51)

    def test_missing_locations(self):
        result = estimate_arrival({"id": 123}, [])

        self.assertIsNone(result["arrival"])
        self.assertEqual(result["method"], "unavailable")

    def test_nearest_gps(self):
        stop = {"id": 123, "nearest_siri_vehicle_location_id": 2}

        locations = [
            {
                "id": 2,
                "siri_ride_stop_id": 123,
                "recorded_at_time": datetime.fromisoformat("2026-12-01T13:08:19+00:00"),
                "distance_from_siri_ride_stop_meters": 50,
            }
        ]

        result = estimate_arrival(stop, locations)

        self.assertEqual(result["method"], "nearest_gps")

    def test_nearest_gps_at_threshold(self):
        stop = {"id": 123, "nearest_siri_vehicle_location_id": 2}
        locations = [
            {
                "id": 2,
                "siri_ride_stop_id": 123,
                "recorded_at_time": datetime.fromisoformat("2026-12-01T13:08:19+00:00"),
                "distance_from_siri_ride_stop_meters": 50,
            }
        ]

        result = estimate_arrival(stop, locations)

        self.assertEqual(result["method"], "nearest_gps")

    def test_nearest_gps_above_threshold(self):
        stop = {"id": 123, "nearest_siri_vehicle_location_id": 2}
        locations = [
            {
                "id": 1,
                "siri_ride_stop_id": 123,
                "recorded_at_time": datetime.fromisoformat("2026-12-01T13:08:00+00:00"),
            },
            {
                "id": 2,
                "siri_ride_stop_id": 123,
                "recorded_at_time": datetime.fromisoformat("2026-12-01T13:08:19+00:00"),
                "distance_from_siri_ride_stop_meters": 51,
            },
        ]

        result = estimate_arrival(stop, locations)

        self.assertEqual(result["method"], "first_association")
        self.assertEqual(
            result["arrival"], datetime.fromisoformat("2026-12-01T13:08:00+00:00")
        )


if __name__ == "__main__":
    unittest.main()
