"""The shape of the file, checked before any value is looked at."""

from __future__ import annotations

from conftest import checks, messages
from pmscheck.checks.structure import (
    CHECK_DUPLICATE_ID,
    CHECK_MISSING_ID,
    CHECK_REQUIRED_COLUMNS,
    CHECK_UNKNOWN_COLUMNS,
    check_structure,
)
from pmscheck.findings import Severity

FULL = (
    "Confirmation No,Last Name,Check-In Date,Check-Out Date,Room No,"
    "Room Type,Adults,Status\n"
    "RES-1,Garcia,2026-04-03,2026-04-07,201,DBL,2,confirmed"
)


class TestRequiredColumns:
    def test_a_complete_file_is_quiet(self, table_from):
        assert CHECK_REQUIRED_COLUMNS not in checks(check_structure(table_from(FULL)))

    def test_a_missing_required_column_is_an_error(self, table_from):
        table = table_from(
            "Last Name,Check-In Date,Check-Out Date\nGarcia,2026-04-03,2026-04-07"
        )
        required = [
            f for f in check_structure(table)
            if f.check == CHECK_REQUIRED_COLUMNS and f.severity is Severity.ERROR
        ]
        assert required and required[0].column == "reservation_id"

    def test_a_missing_recommended_column_is_only_a_warning(self, table_from):
        table = table_from(
            "Confirmation No,Last Name,Check-In Date,Check-Out Date\n"
            "RES-1,Garcia,2026-04-03,2026-04-07"
        )
        warnings = [
            f for f in check_structure(table)
            if f.check == CHECK_REQUIRED_COLUMNS and f.severity is Severity.WARNING
        ]
        assert {f.column for f in warnings} == {"room", "room_type", "adults", "status"}


class TestUnknownColumns:
    def test_an_unrecognised_column_is_a_note(self, table_from):
        findings = check_structure(table_from(
            FULL.replace("Status\n", "Status,Housekeeping Notes\n").replace(
                ",confirmed", ",confirmed,leave early"
            )
        ))
        unknown = [f for f in findings if f.check == CHECK_UNKNOWN_COLUMNS]
        assert unknown and unknown[0].severity is Severity.INFO
        assert "Housekeeping Notes" in unknown[0].message

    def test_recognised_columns_are_not_reported(self, table_from):
        assert CHECK_UNKNOWN_COLUMNS not in checks(check_structure(table_from(FULL)))


class TestReservationIds:
    def test_a_repeated_id_names_the_row_it_first_appeared_in(self, table_from):
        table = table_from(
            FULL + "\nRES-1,Smith,2026-04-10,2026-04-14,202,DBL,1,confirmed"
        )
        duplicates = [f for f in check_structure(table) if f.check == CHECK_DUPLICATE_ID]
        assert duplicates[0].row == 3
        assert "already appears in row 2" in duplicates[0].message

    def test_an_empty_id_is_an_error(self, table_from):
        table = table_from(
            FULL + "\n,Smith,2026-04-10,2026-04-14,202,DBL,1,confirmed"
        )
        missing = [f for f in check_structure(table) if f.check == CHECK_MISSING_ID]
        assert missing and missing[0].row == 3

    def test_distinct_ids_are_quiet(self, table_from):
        table = table_from(
            FULL + "\nRES-2,Smith,2026-04-10,2026-04-14,202,DBL,1,confirmed"
        )
        assert CHECK_DUPLICATE_ID not in checks(check_structure(table))

    def test_an_empty_id_is_not_counted_as_a_duplicate_of_another_empty_one(self, table_from):
        table = table_from(
            FULL
            + "\n,Smith,2026-04-10,2026-04-14,202,DBL,1,confirmed"
            + "\n,Rossi,2026-04-12,2026-04-15,203,DBL,1,confirmed"
        )
        findings = check_structure(table)
        assert len([f for f in findings if f.check == CHECK_MISSING_ID]) == 2
        assert CHECK_DUPLICATE_ID not in checks(findings)
