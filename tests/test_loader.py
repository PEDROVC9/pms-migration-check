"""Reading the file: the part that has to cope with whatever the hotel sends."""

from __future__ import annotations

import pytest

from conftest import checks
from pmscheck.errors import EmptyFileError, FileFormatError
from pmscheck.loader import canonical_name, load, normalise_header

HEADER = "Confirmation No,Last Name,Check-In Date,Check-Out Date"
ROW = "RES-1,Garcia,2026-04-03,2026-04-07"


class TestNormaliseHeader:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("Check-In Date", "check_in_date"),
            ("  CHECK IN DATE  ", "check_in_date"),
            ("Room#", "room"),
            ("Guest e-mail", "guest_e_mail"),
            ("\ufeffConfirmation No", "confirmation_no"),
            ("___room___", "room"),
        ],
    )
    def test_spellings_collapse_to_one_form(self, raw, expected):
        assert normalise_header(raw) == expected

    def test_byte_order_mark_does_not_hide_the_first_column(self):
        # Excel on Windows writes one. Without stripping it, the first column
        # never matches an alias and every file looks like it lacks an id.
        assert canonical_name("\ufeffConfirmation No") == "reservation_id"


class TestAliases:
    @pytest.mark.parametrize(
        "header,canonical",
        [
            ("Arrival", "arrival"),
            ("check_in", "arrival"),
            ("CheckInDate", "arrival"),
            ("Departure Date", "departure"),
            ("checkout", "departure"),
            ("Booking Reference", "reservation_id"),
            ("Room No", "room"),
            ("E-mail", "email"),
            ("Rate Plan", "rate_code"),
        ],
    )
    def test_real_export_headers_are_recognised(self, header, canonical):
        assert canonical_name(header) == canonical

    def test_an_unknown_header_is_not_forced_into_a_canonical_name(self):
        assert canonical_name("Housekeeping Notes") is None


class TestRowNumbers:
    def test_first_record_is_row_two(self, table_from):
        table = table_from(f"{HEADER}\n{ROW}")
        assert table.row_numbers == (2,)

    def test_numbers_match_what_a_spreadsheet_shows(self, table_from):
        table = table_from(f"{HEADER}\n{ROW}\n{ROW}\n{ROW}")
        assert table.row_numbers == (2, 3, 4)


class TestDelimiters:
    def test_semicolons_are_read_as_separators(self, table_from):
        # Spanish and French Excel write CSV this way, and read as commas the
        # whole file arrives as one column.
        table = table_from(
            "Confirmation No;Last Name;Check-In Date;Check-Out Date\n"
            "RES-1;Garcia;2026-04-03;2026-04-07"
        )
        assert table.has("reservation_id")
        assert table.rows[0]["last_name"] == "Garcia"

    def test_tabs_are_read_as_separators(self, table_from):
        table = table_from(
            "Confirmation No\tLast Name\tCheck-In Date\tCheck-Out Date\n"
            "RES-1\tGarcia\t2026-04-03\t2026-04-07"
        )
        assert table.rows[0]["last_name"] == "Garcia"


class TestRefusals:
    def test_a_file_with_only_headers_is_refused(self, write_csv):
        with pytest.raises(EmptyFileError):
            load(write_csv(HEADER))

    def test_blank_lines_are_not_records(self, table_from):
        table = table_from(f"{HEADER}\n{ROW}\n,,,\n{ROW}")
        assert len(table.rows) == 2

    def test_a_missing_file_says_so(self, tmp_path):
        with pytest.raises(FileFormatError, match="does not exist"):
            load(tmp_path / "nope.csv")

    def test_legacy_excel_is_refused_with_the_way_out(self, tmp_path):
        path = tmp_path / "export.xls"
        path.write_text("whatever", encoding="utf-8")
        with pytest.raises(FileFormatError, match="save as .xlsx"):
            load(path)

    def test_an_unknown_extension_is_refused(self, tmp_path):
        path = tmp_path / "export.pdf"
        path.write_text("whatever", encoding="utf-8")
        with pytest.raises(FileFormatError, match="Use CSV or XLSX"):
            load(path)


class TestValues:
    def test_surrounding_whitespace_is_stripped(self, table_from):
        table = table_from(f"{HEADER}\nRES-1 ,  Garcia  ,2026-04-03,2026-04-07")
        assert table.rows[0]["last_name"] == "Garcia"
        assert table.rows[0]["reservation_id"] == "RES-1"

    def test_a_short_row_is_padded_rather_than_dropped(self, table_from):
        table = table_from(f"{HEADER}\nRES-1,Garcia")
        assert table.rows[0]["arrival"] == ""

    def test_unknown_columns_are_kept_under_their_normalised_name(self, table_from):
        table = table_from(
            f"{HEADER},Housekeeping Notes\n{ROW},leave early"
        )
        assert table.rows[0]["housekeeping_notes"] == "leave early"

    def test_original_header_is_remembered_for_the_report(self, table_from):
        table = table_from(f"{HEADER}\n{ROW}")
        assert table.original_header("arrival") == "Check-In Date"
