"""Tests for the BusWatch command-line interface, without external API calls."""

import io
import json
import unittest
from datetime import date, datetime, time
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

from main import main, parse_args


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.base_args = [
            "--line", "480",
            "--operator-ref", "3",
            "--direction", "1",
            "--alternative", "2",
            "--stop-code", "250",
            "--start-date", "2026-07-01",
        ]

    @patch("main.analyze_period")
    def test_main_forwards_configured_inputs_and_prints_json(self, analyze_period):
        analyze_period.return_value = [
            {"line_number": "480", "stop_code": 250,
             "scheduled_arrival": datetime.fromisoformat("2026-07-01T05:10:00+00:00"),
             "delay_seconds": -120, "status": "estimated"},
        ]
        output = io.StringIO()
        with redirect_stdout(output):
            main(self.base_args + [
                "--end-date", "2026-07-03",
                "--departure-time", "08:00",
                "--departure-time", "09:15",
            ])

        analyze_period.assert_called_once_with(
            start_date=date(2026, 7, 1), end_date=date(2026, 7, 3),
            line_number="480", operator_ref=3, direction="1", alternative="2",
            stop_code=250, departure_times=[time(8), time(9, 15)],
        )
        result, = json.loads(output.getvalue())
        self.assertEqual(result["delay_seconds"], -120)
        self.assertEqual(result["scheduled_arrival"], "2026-07-01T08:10:00+03:00")

    @patch("main.analyze_period", return_value=[])
    def test_all_departures_is_explicit_and_end_date_defaults_to_start(self, analyze_period):
        with redirect_stdout(io.StringIO()):
            main(self.base_args + ["--all-departures"])

        analyze_period.assert_called_once_with(
            start_date=date(2026, 7, 1), end_date=date(2026, 7, 1),
            line_number="480", operator_ref=3, direction="1", alternative="2",
            stop_code=250, departure_times=None,
        )

    def test_accepts_line_and_alternative_as_strings(self):
        args = parse_args([
            "--line", "4A", "--operator-ref", "18",
            "--direction", "2", "--alternative", "00",
            "--stop-code", "102", "--start-date", "2026-12-01",
            "--departure-time", "15:05",
        ])
        self.assertEqual(args.line_number, "4A")
        self.assertEqual(args.alternative, "00")
        self.assertEqual(args.departure_times, [time(15, 5)])

    @patch("main.analyze_period")
    def test_invalid_inputs_fail_before_analysis(self, analyze_period):
        invalid_arguments = [
            [],
            self.base_args,  # must choose a departure filter or all departures
            self.base_args + ["--all-departures", "--departure-time", "08:00"],
            self.base_args + ["--departure-time", "24:00"],
            self.base_args + ["--departure-time", "8:00"],
            self.base_args + ["--departure-time", "08:00", "--end-date", "2026-06-30"],
            self.base_args + ["--all-departures", "--end-date", "2026-02-30"],
            self.base_args + ["--all-departures", "--stop-code", "0"],
            self.base_args + ["--all-departures", "--operator-ref", "abc"],
        ]
        for arguments in invalid_arguments:
            with self.subTest(arguments=arguments), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(arguments)
                self.assertEqual(error.exception.code, 2)

        analyze_period.assert_not_called()


if __name__ == "__main__":
    unittest.main()
