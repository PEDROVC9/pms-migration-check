"""The example files are documentation, so they are tested like documentation.

A README that shows output nobody re-runs drifts away from the tool within a
release or two. These lock each example to what it is there to demonstrate.
"""

from __future__ import annotations

from conftest import checks
from pmscheck import check_file
from pmscheck.findings import Severity
from pmscheck.runner import load_reference


class TestCleanExample:
    def test_it_has_no_errors_and_no_warnings(self, examples):
        report = check_file(
            examples / "reservations_clean.csv",
            rooms=load_reference(examples / "rooms.csv"),
            rate_codes=load_reference(examples / "rate_codes.csv"),
        )
        assert report.findings == []

    def test_back_to_back_stays_in_room_204_are_not_a_clash(self, examples):
        # Two reservations share room 204 on consecutive stays. If the overlap
        # rule ever starts using closed intervals, this is what catches it.
        report = check_file(examples / "reservations_clean.csv")
        assert "room-overlap" not in checks(report.findings)


class TestMessyExample:
    def test_every_check_the_file_was_built_to_trip_is_tripped(self, examples):
        report = check_file(
            examples / "reservations_messy.csv",
            rooms=load_reference(examples / "rooms.csv"),
            rate_codes=load_reference(examples / "rate_codes.csv"),
            max_year=2031,
        )
        assert checks(report.findings) == {
            "amount-format",
            "broken-encoding",
            "currency-code",
            "date-value",
            "duplicate-guest",
            "duplicate-reservation-id",
            "email-format",
            "missing-reservation-id",
            "occupancy-count",
            "phone-format",
            "room-overlap",
            "room-type-conflict",
            "stay-length",
            "status-value",
            "unknown-columns",
            "unknown-rate-code",
            "unknown-room",
        }

    def test_both_planted_overlaps_are_found(self, examples):
        report = check_file(examples / "reservations_messy.csv")
        overlaps = [f for f in report.findings if f.check == "room-overlap"]
        assert len(overlaps) == 2
        assert {"'202'", "'204'"} == {
            part for f in overlaps for part in f.message.split() if part.startswith("'2")
        }

    def test_the_verdict_refuses_the_import(self, examples):
        report = check_file(examples / "reservations_messy.csv")
        assert report.worst() is Severity.ERROR


class TestAmbiguousExample:
    def test_it_has_no_errors_at_all(self, examples):
        # The file is internally consistent. That is exactly why it is
        # dangerous, and why the warning has to exist.
        report = check_file(examples / "reservations_ambiguous.csv")
        assert report.errors == 0

    def test_both_date_columns_are_reported_as_undecidable(self, examples):
        report = check_file(examples / "reservations_ambiguous.csv")
        ambiguous = [f for f in report.findings if f.check == "date-format"]
        assert len(ambiguous) == 2
        assert all("ambiguous" in f.message for f in ambiguous)
