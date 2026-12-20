"""The three things a review of the first version turned up.

Each of these passed silently before: the file loaded, the checks ran, and the
report said nothing. That is the failure mode worth testing against, because a
validator that stays quiet is indistinguishable from a file that is fine.
"""

from __future__ import annotations

from conftest import checks, messages
from pmscheck.checks.fields import CHECK_ENCODING, check_fields
from pmscheck.checks.occupancy import CHECK_ROOM_TYPE, check_room_types
from pmscheck.checks.structure import CHECK_DUPLICATE_COLUMN, check_structure
from pmscheck.findings import Severity
from pmscheck.loader import load


class TestDuplicateColumns:
    HEADER = "Confirmation No,Last Name,Check-In Date,Check-Out Date,Status,Status"
    ROW = "RES-1,Garcia,2026-04-03,2026-04-07,confirmed,cancelled"

    def test_no_value_is_lost_when_a_header_repeats(self, table_from):
        # Before the fix, the dict keyed by header kept the last column and the
        # first one vanished: a reservation read as cancelled when it was not.
        table = table_from(f"{self.HEADER}\n{self.ROW}")
        assert len(table.rows[0]) == 6
        assert table.rows[0]["status"] == "confirmed"
        assert table.rows[0]["status__2"] == "cancelled"

    def test_the_repeat_is_reported_rather_than_resolved(self, table_from):
        findings = check_structure(table_from(f"{self.HEADER}\n{self.ROW}"))
        duplicates = [f for f in findings if f.check == CHECK_DUPLICATE_COLUMN]
        assert duplicates and duplicates[0].severity is Severity.ERROR
        assert "appears more than once" in duplicates[0].message

    def test_the_first_column_is_the_one_that_gets_checked(self, table_from):
        table = table_from(f"{self.HEADER}\n{self.ROW}")
        assert table.original_header("status") == "Status"

    def test_a_file_without_repeats_says_nothing(self, table_from):
        table = table_from(
            "Confirmation No,Last Name,Check-In Date,Check-Out Date\n"
            "RES-1,Garcia,2026-04-03,2026-04-07"
        )
        assert table.duplicate_headers == ()
        assert CHECK_DUPLICATE_COLUMN not in checks(check_structure(table))


class TestBrokenEncoding:
    HEADER = "Confirmation No,Last Name,First Name,Check-In Date,Check-Out Date"

    def row(self, last: str, first: str = "Lucia") -> str:
        return f"{self.HEADER}\nRES-1,{last},{first},2026-04-03,2026-04-07"

    def test_utf8_read_as_windows_1252_is_caught(self, table_from):
        # "Garcia" with an accent, written as UTF-8 and read as cp1252.
        findings = check_fields(table_from(self.row("Garc\u00c3\u00ada")))
        encoding = [f for f in findings if f.check == CHECK_ENCODING]
        assert encoding and encoding[0].severity is Severity.ERROR
        assert "re-export it as utf-8" in encoding[0].message.lower()

    def test_a_mangled_smart_quote_is_caught(self, table_from):
        findings = check_fields(table_from(self.row("O\u00e2\u20ac\u2122Brien")))
        assert CHECK_ENCODING in checks(findings)

    def test_correct_accents_are_not_a_problem(self, table_from):
        # The point of the check is to catch damage, not to flag every name
        # that is not English.
        findings = check_fields(table_from(self.row("Garc\u00eda", "Luc\u00eda")))
        assert CHECK_ENCODING not in checks(findings)

    def test_plain_ascii_is_not_a_problem(self, table_from):
        assert CHECK_ENCODING not in checks(check_fields(table_from(self.row("Smith"))))

    def test_one_finding_per_column_not_per_row(self, table_from):
        text = self.HEADER
        for index in range(1, 6):
            text += f"\nRES-{index},Garc\u00c3\u00ada,Lucia,2026-04-03,2026-04-07"
        findings = [f for f in check_fields(table_from(text)) if f.check == CHECK_ENCODING]
        assert len(findings) == 1
        assert "5 value(s) like it" in findings[0].message

    def test_the_finding_points_at_the_first_damaged_row(self, table_from):
        text = self.HEADER
        text += "\nRES-1,Smith,Oliver,2026-04-03,2026-04-07"
        text += "\nRES-2,Garc\u00c3\u00ada,Lucia,2026-04-05,2026-04-09"
        findings = [f for f in check_fields(table_from(text)) if f.check == CHECK_ENCODING]
        assert findings[0].row == 3


class TestRoomTypeConflict:
    HEADER = (
        "Confirmation No,Last Name,Check-In Date,Check-Out Date,Room No,Room Type"
    )

    def rows(self, *pairs: tuple[str, str]) -> str:
        lines = [self.HEADER]
        for index, (room, room_type) in enumerate(pairs, start=1):
            lines.append(
                f"RES-{index},Guest{index},2026-04-0{index},2026-04-1{index},"
                f"{room},{room_type}"
            )
        return "\n".join(lines)

    def test_one_room_with_two_types_is_flagged(self, table_from):
        findings = check_room_types(table_from(self.rows(("204", "DBL"), ("204", "SUI"))))
        assert findings and findings[0].severity is Severity.WARNING
        assert "DBL, SUI" in findings[0].message

    def test_the_same_type_twice_is_normal(self, table_from):
        assert not check_room_types(table_from(self.rows(("204", "DBL"), ("204", "DBL"))))

    def test_case_does_not_create_a_conflict(self, table_from):
        assert not check_room_types(table_from(self.rows(("204", "dbl"), ("204", "DBL"))))

    def test_different_rooms_do_not_conflict(self, table_from):
        assert not check_room_types(table_from(self.rows(("204", "DBL"), ("205", "SUI"))))

    def test_an_empty_type_is_not_a_second_type(self, table_from):
        assert not check_room_types(table_from(self.rows(("204", "DBL"), ("204", ""))))

    def test_a_file_without_a_room_type_column_runs_no_check(self, table_from):
        table = table_from(
            "Confirmation No,Last Name,Check-In Date,Check-Out Date,Room No\n"
            "RES-1,Garcia,2026-04-03,2026-04-07,204"
        )
        assert not check_room_types(table)


class TestSuiteIsPortable:
    def test_the_examples_are_found_by_absolute_path(self, examples):
        # The suite used to pass from the repository root and fail from
        # anywhere else. Nothing here may depend on the working directory.
        assert (examples / "reservations_clean.csv").is_absolute()
        assert load(examples / "reservations_clean.csv").rows
