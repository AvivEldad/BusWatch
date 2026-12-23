"""Validate all CLI inputs locally before the collector can run."""

import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from main import main, parse_args


class TestCLIValidation(unittest.TestCase):
    def setUp(self):
        self.options = {
            "--line": "4A",
            "--operator-ref": "18",
            "--direction": "2",
            "--alternative": "00",
            "--stop-code": "102",
            "--start-date": "2024-02-29",
        }

    def arguments(self, overrides=None, omit=None):
        options = {**self.options, **(overrides or {})}
        return [part for flag, value in options.items()
                if flag != omit for part in (flag, value)]

    def assert_invalid(self, arguments, expected_error):
        # Use the real entry point; invalid input must not trigger collection.
        with patch("main.analyze_period") as analyze, redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as error:
                main(arguments)
            self.assertEqual(error.exception.code, 2)
            self.assertIn(expected_error, stderr.getvalue())
            analyze.assert_not_called()

    def test_every_required_argument_is_required(self):
        for flag in self.options:
            with self.subTest(flag=flag):
                self.assert_invalid(self.arguments(omit=flag) + ["--all-departures"], flag)

    def test_text_identifiers_cannot_be_blank(self):
        for flag in ("--line", "--direction", "--alternative"):
            for value in ("", " ", "\t\n"):
                with self.subTest(flag=flag, value=value):
                    self.assert_invalid(self.arguments({flag: value}) + ["--all-departures"], flag)

    def test_text_identifiers_are_not_coerced_to_integers(self):
        args = parse_args(self.arguments({
            "--line": " 4A ", "--direction": " 02 ", "--alternative": " 00 ",
        }) + ["--all-departures"])
        self.assertEqual(args.line_number, "4A")
        self.assertEqual(args.direction, "02")
        self.assertEqual(args.alternative, "00")

    def test_numeric_refs_must_be_positive_decimal_integers(self):
        for flag in ("--operator-ref", "--stop-code"):
            for value in ("", "0", "-1", "1.5", "1_0", "abc", " 2 ", "+2"):
                with self.subTest(flag=flag, value=value):
                    self.assert_invalid(self.arguments({flag: value}) + ["--all-departures"], flag)
        args = parse_args(self.arguments({"--operator-ref": "1", "--stop-code": "001"}) +
                          ["--all-departures"])
        self.assertEqual(args.operator_ref, 1)
        self.assertEqual(args.stop_code, 1)

    def test_start_and_end_dates_must_be_real_iso_calendar_dates(self):
        for flag in ("--start-date", "--end-date"):
            for value in ("", "2025-02-29", "2024-2-29", "20240229", "29/02/2024"):
                with self.subTest(flag=flag, value=value):
                    self.assert_invalid(self.arguments({flag: value}) + ["--all-departures"], flag)

    def test_end_date_must_not_precede_start_date(self):
        self.assert_invalid(self.arguments({"--end-date": "2024-02-28"}) + ["--all-departures"],
                            "--end-date must be on or after --start-date")
        args = parse_args(self.arguments({"--end-date": "2024-02-29"}) + ["--all-departures"])
        self.assertEqual(args.end_date, args.start_date)

    def test_departure_time_must_be_valid_strict_24_hour_time(self):
        for value in ("", "8:00", "24:00", "12:60", "12:30:00", "noon"):
            with self.subTest(value=value):
                self.assert_invalid(self.arguments() + ["--departure-time", value],
                                    "--departure-time")
        args = parse_args(self.arguments() +
                          ["--departure-time", "00:00", "--departure-time", "23:59"])
        self.assertEqual(len(args.departure_times), 2)

    def test_departure_selection_must_be_explicit_and_exclusive(self):
        self.assert_invalid(self.arguments(), "--departure-time")
        self.assert_invalid(self.arguments() + ["--all-departures", "--departure-time", "12:00"],
                            "--all-departures")
        args = parse_args(self.arguments() + ["--all-departures"])
        self.assertIsNone(args.departure_times)

    def test_unknown_argument_rejected(self):
        self.assert_invalid(self.arguments() + ["--all-departures", "--unknown"], "--unknown")


if __name__ == "__main__":
    unittest.main()
