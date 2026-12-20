"""Dates, and the question the file cannot answer about them."""

from __future__ import annotations

from datetime import date

import pytest

from conftest import checks, messages
from pmscheck.checks.dates import (
    CHECK_DATE_FORMAT,
    CHECK_DATE_VALUE,
    CHECK_STAY_LENGTH,
    DateOrder,
    analyse_column,
    check_dates,
    default_max_year,
    parse_date,
)
from pmscheck.findings import Severity

HEADER = "Confirmation No,Last Name,Check-In Date,Check-Out Date,Room No,Adults,Status"


def rows(*pairs: tuple[str, str]) -> str:
    lines = [HEADER]
    for index, (arrival, departure) in enumerate(pairs, start=1):
        lines.append(
            f"RES-{index},Guest{index},{arrival},{departure},"
            f"{200 + index},2,confirmed"
        )
    return "\n".join(lines)


class TestOrderDetection:
    def test_a_day_above_twelve_proves_the_column_is_day_first(self):
        analysis = analyse_column(["15/04/2026", "03/04/2026"], [2, 3], "Arrival")
        assert analysis.order == DateOrder.DMY
        assert analysis.day_first_evidence == "15/04/2026"

    def test_a_second_part_above_twelve_proves_month_first(self):
        analysis = analyse_column(["04/15/2026", "04/03/2026"], [2, 3], "Arrival")
        assert analysis.order == DateOrder.MDY

    def test_evidence_for_both_orders_means_the_file_was_stitched_together(self):
        analysis = analyse_column(["15/04/2026", "04/15/2026"], [2, 3], "Arrival")
        assert analysis.order == DateOrder.CONTRADICTORY

    def test_no_day_above_twelve_leaves_the_order_undecidable(self):
        # This is the whole point of the check: the data is consistent, looks
        # fine, and still cannot be read without asking the source system.
        analysis = analyse_column(["03/04/2026", "05/06/2026"], [2, 3], "Arrival")
        assert analysis.order == DateOrder.AMBIGUOUS
        assert not analysis.resolved

    def test_year_first_is_never_ambiguous(self):
        analysis = analyse_column(["2026-04-03", "2026-06-05"], [2, 3], "Arrival")
        assert analysis.order == DateOrder.ISO
        assert analysis.resolved

    def test_a_written_month_is_unambiguous(self):
        analysis = analyse_column(["03-Apr-2026", "05 June 2026"], [2, 3], "Arrival")
        assert analysis.order == DateOrder.ISO

    def test_values_that_are_not_dates_are_collected(self):
        analysis = analyse_column(["2026-04-03", "soon", ""], [2, 3, 4], "Arrival")
        assert analysis.unparseable == [(3, "soon")]

    def test_empty_cells_are_not_unparseable(self):
        analysis = analyse_column(["", "   "], [2, 3], "Arrival")
        assert analysis.unparseable == []


class TestParseDate:
    @pytest.mark.parametrize(
        "value,order,expected",
        [
            ("2026-04-03", DateOrder.ISO, date(2026, 4, 3)),
            ("2026/04/03", DateOrder.ISO, date(2026, 4, 3)),
            ("2026-04-03T00:00:00", DateOrder.ISO, date(2026, 4, 3)),
            ("03/04/2026", DateOrder.DMY, date(2026, 4, 3)),
            ("03/04/2026", DateOrder.MDY, date(2026, 3, 4)),
            ("03-04-2026", DateOrder.DMY, date(2026, 4, 3)),
            ("03.04.2026", DateOrder.DMY, date(2026, 4, 3)),
            ("03/04/26", DateOrder.DMY, date(2026, 4, 3)),
            ("03-Apr-2026", DateOrder.DMY, date(2026, 4, 3)),
            ("April 3, 2026", DateOrder.MDY, date(2026, 4, 3)),
        ],
    )
    def test_the_formats_a_pms_actually_exports(self, value, order, expected):
        assert parse_date(value, order) == expected

    def test_the_same_string_is_two_different_days_under_the_two_orders(self):
        # 3 April or 4 March. Nothing in the value decides it.
        assert parse_date("03/04/2026", DateOrder.DMY) != parse_date(
            "03/04/2026", DateOrder.MDY
        )

    @pytest.mark.parametrize("value", ["", "   ", "soon", "32/01/2026", "2026-13-01"])
    def test_what_cannot_be_a_date_returns_nothing(self, value):
        assert parse_date(value, DateOrder.DMY) is None


class TestFormatFindings:
    def test_an_ambiguous_column_is_reported_once_not_once_per_row(self, table_from):
        findings, _ = check_dates(table_from(rows(("03/04/2026", "07/04/2026"))))
        format_findings = [f for f in findings if f.check == CHECK_DATE_FORMAT]
        assert len(format_findings) == 2  # one per date column, not per row
        assert all(f.severity is Severity.WARNING for f in format_findings)

    def test_a_contradictory_column_is_an_error_not_a_warning(self, table_from):
        table = table_from(
            rows(("15/04/2026", "19/04/2026"), ("04/15/2026", "04/19/2026"))
        )
        findings, _ = check_dates(table)
        contradictions = [
            f for f in findings
            if f.check == CHECK_DATE_FORMAT and f.severity is Severity.ERROR
        ]
        assert contradictions
        assert "more than one source" in contradictions[0].message

    def test_a_resolved_column_says_nothing(self, table_from):
        findings, _ = check_dates(table_from(rows(("2026-04-03", "2026-04-07"))))
        assert CHECK_DATE_FORMAT not in checks(findings)

    def test_an_unreadable_date_points_at_its_row(self, table_from):
        findings, _ = check_dates(table_from(rows(("2026-04-03", "whenever"))))
        bad = [f for f in findings if f.check == CHECK_DATE_VALUE]
        assert bad[0].row == 2
        assert bad[0].column == "Check-Out Date"


class TestStayLength:
    def test_departure_before_arrival_is_an_error(self, table_from):
        findings, _ = check_dates(table_from(rows(("2026-04-19", "2026-04-15"))))
        stay = [f for f in findings if f.check == CHECK_STAY_LENGTH]
        assert stay[0].severity is Severity.ERROR
        assert "4 day(s) before arrival" in stay[0].message

    def test_a_zero_night_stay_is_an_error(self, table_from):
        findings, _ = check_dates(table_from(rows(("2026-04-15", "2026-04-15"))))
        stay = [f for f in findings if f.check == CHECK_STAY_LENGTH]
        assert stay[0].severity is Severity.ERROR
        assert "zero nights" in stay[0].message

    def test_an_implausibly_long_stay_is_a_warning(self, table_from):
        findings, _ = check_dates(table_from(rows(("2026-04-15", "2028-04-15"))))
        stay = [f for f in findings if f.check == CHECK_STAY_LENGTH]
        assert stay[0].severity is Severity.WARNING

    def test_the_long_stay_threshold_moves(self, table_from):
        table = table_from(rows(("2026-04-15", "2026-06-15")))
        assert not [f for f in check_dates(table)[0] if f.check == CHECK_STAY_LENGTH]
        findings, _ = check_dates(table, max_nights=30)
        assert [f for f in findings if f.check == CHECK_STAY_LENGTH]

    def test_an_ordinary_stay_says_nothing(self, table_from):
        findings, _ = check_dates(table_from(rows(("2026-04-15", "2026-04-19"))))
        assert CHECK_STAY_LENGTH not in checks(findings)


class TestYearWindow:
    def test_a_year_far_ahead_is_flagged(self, table_from):
        findings, _ = check_dates(
            table_from(rows(("18/04/2062", "25/04/2062"))), max_year=2031
        )
        assert "outside 2000-2031" in messages(findings)

    def test_a_year_far_behind_is_flagged(self, table_from):
        findings, _ = check_dates(table_from(rows(("18/04/1026", "25/04/1026"))))
        assert "Almost always a typo" in messages(findings)

    def test_the_upper_edge_follows_the_clock(self):
        # A tool whose idea of "too far ahead" was frozen when it was written
        # starts rejecting valid bookings a few years later.
        assert default_max_year(date(2026, 1, 1)) == 2031
        assert default_max_year(date(2030, 1, 1)) == 2035


class TestParsedDates:
    def test_parsed_dates_come_back_keyed_by_spreadsheet_row(self, table_from):
        _, parsed = check_dates(
            table_from(rows(("2026-04-15", "2026-04-19"), ("2026-04-20", "2026-04-22")))
        )
        assert parsed.arrivals == {2: date(2026, 4, 15), 3: date(2026, 4, 20)}
        assert parsed.nights(2) == 4

    def test_forcing_the_order_overrides_the_deduction(self, table_from):
        table = table_from(rows(("03/04/2026", "07/04/2026")))
        _, as_written = check_dates(table, DateOrder.DMY)
        _, as_american = check_dates(table, DateOrder.MDY)
        assert as_written.arrivals[2] == date(2026, 4, 3)
        assert as_american.arrivals[2] == date(2026, 3, 4)

    def test_nights_is_none_when_a_date_is_missing(self, table_from):
        _, parsed = check_dates(table_from(rows(("2026-04-15", ""))))
        assert parsed.nights(2) is None
