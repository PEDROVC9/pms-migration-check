"""The checks that need the whole file: two rows four hundred apart."""

from __future__ import annotations

from conftest import checks, messages
from pmscheck.checks.dates import check_dates
from pmscheck.checks.occupancy import (
    CHECK_DUPLICATE_GUEST,
    CHECK_ROOM_OVERLAP,
    CHECK_UNKNOWN_RATE,
    CHECK_UNKNOWN_ROOM,
    check_duplicate_guests,
    check_occupancy,
    check_reference,
)
from pmscheck.findings import Severity

HEADER = (
    "Confirmation No,Last Name,First Name,E-mail,Check-In Date,Check-Out Date,"
    "Room No,Rate Plan,Status"
)


def stays(*entries) -> str:
    """entries: (room, arrival, departure[, status[, email, last, first]])"""

    lines = [HEADER]
    for index, entry in enumerate(entries, start=1):
        room, arrival, departure = entry[0], entry[1], entry[2]
        status = entry[3] if len(entry) > 3 else "confirmed"
        email = entry[4] if len(entry) > 4 else f"guest{index}@example.com"
        last = entry[5] if len(entry) > 5 else f"Guest{index}"
        first = entry[6] if len(entry) > 6 else "A"
        lines.append(
            f"RES-{index},{last},{first},{email},{arrival},{departure},"
            f"{room},BAR,{status}"
        )
    return "\n".join(lines)


def occupancy_of(table):
    _, parsed = check_dates(table)
    return check_occupancy(table, parsed)


class TestRoomOverlap:
    def test_two_live_reservations_in_one_room_clash(self, table_from):
        findings = occupancy_of(table_from(stays(
            ("204", "2026-04-17", "2026-04-22"),
            ("204", "2026-04-19", "2026-04-23"),
        )))
        assert len(findings) == 1
        assert findings[0].severity is Severity.ERROR
        assert "3 night(s)" in findings[0].message

    def test_back_to_back_stays_do_not_clash(self, table_from):
        # One guest leaves on the 19th, the next arrives on the 19th. They
        # share a date and no night. Flagging it would bury the real clashes.
        assert not occupancy_of(table_from(stays(
            ("204", "2026-04-15", "2026-04-19"),
            ("204", "2026-04-19", "2026-04-23"),
        )))

    def test_different_rooms_never_clash(self, table_from):
        assert not occupancy_of(table_from(stays(
            ("204", "2026-04-17", "2026-04-22"),
            ("205", "2026-04-17", "2026-04-22"),
        )))

    def test_a_cancelled_reservation_releases_the_room(self, table_from):
        assert not occupancy_of(table_from(stays(
            ("204", "2026-04-17", "2026-04-22", "cancelled"),
            ("204", "2026-04-19", "2026-04-23", "confirmed"),
        )))

    def test_a_no_show_releases_the_room(self, table_from):
        assert not occupancy_of(table_from(stays(
            ("204", "2026-04-17", "2026-04-22", "no_show"),
            ("204", "2026-04-19", "2026-04-23", "confirmed"),
        )))

    def test_one_stay_inside_another_is_caught(self, table_from):
        findings = occupancy_of(table_from(stays(
            ("204", "2026-04-15", "2026-04-25"),
            ("204", "2026-04-18", "2026-04-20"),
        )))
        assert len(findings) == 1
        assert "2 night(s)" in findings[0].message

    def test_three_in_one_room_report_every_pair(self, table_from):
        findings = occupancy_of(table_from(stays(
            ("204", "2026-04-15", "2026-04-25"),
            ("204", "2026-04-16", "2026-04-20"),
            ("204", "2026-04-17", "2026-04-19"),
        )))
        assert len(findings) == 3

    def test_a_row_with_an_unreadable_date_is_skipped_not_guessed(self, table_from):
        assert not occupancy_of(table_from(stays(
            ("204", "2026-04-17", "whenever"),
            ("204", "2026-04-19", "2026-04-23"),
        )))

    def test_a_reversed_stay_is_left_to_the_date_check(self, table_from):
        # It is already an error there. Letting it into the overlap check would
        # report the same broken row twice under two different names.
        assert not occupancy_of(table_from(stays(
            ("204", "2026-04-22", "2026-04-17"),
            ("204", "2026-04-19", "2026-04-23"),
        )))

    def test_rows_with_no_room_are_skipped(self, table_from):
        assert not occupancy_of(table_from(stays(
            ("", "2026-04-17", "2026-04-22"),
            ("", "2026-04-19", "2026-04-23"),
        )))

    def test_the_message_names_both_rows(self, table_from):
        findings = occupancy_of(table_from(stays(
            ("204", "2026-04-17", "2026-04-22"),
            ("204", "2026-04-19", "2026-04-23"),
        )))
        assert "row 2" in findings[0].message and "row 3" in findings[0].message

    def test_a_file_without_a_room_column_runs_no_overlap_check(self, table_from):
        table = table_from(
            "Confirmation No,Last Name,Check-In Date,Check-Out Date\n"
            "RES-1,Garcia,2026-04-03,2026-04-07"
        )
        assert not occupancy_of(table)


class TestDuplicateGuests:
    def test_one_address_under_two_names_is_flagged(self, table_from):
        findings = check_duplicate_guests(table_from(stays(
            ("201", "2026-04-15", "2026-04-19", "confirmed", "l@example.com", "Garcia", "Lucia"),
            ("202", "2026-04-20", "2026-04-24", "confirmed", "l@example.com", "Garcia", "Lucia M."),
        )))
        assert len(findings) == 1
        assert findings[0].severity is Severity.WARNING

    def test_the_same_name_twice_is_a_repeat_guest_not_a_duplicate(self, table_from):
        assert not check_duplicate_guests(table_from(stays(
            ("201", "2026-04-15", "2026-04-19", "confirmed", "l@example.com", "Garcia", "Lucia"),
            ("202", "2026-04-20", "2026-04-24", "confirmed", "l@example.com", "Garcia", "Lucia"),
        )))

    def test_case_and_spacing_do_not_make_two_people(self, table_from):
        assert not check_duplicate_guests(table_from(stays(
            ("201", "2026-04-15", "2026-04-19", "confirmed", "l@example.com", "GARCIA", "Lucia"),
            ("202", "2026-04-20", "2026-04-24", "confirmed", "l@example.com", "garcia", " Lucia "),
        )))

    def test_rows_without_an_address_are_not_grouped_together(self, table_from):
        assert not check_duplicate_guests(table_from(stays(
            ("201", "2026-04-15", "2026-04-19", "confirmed", "", "Garcia", "Lucia"),
            ("202", "2026-04-20", "2026-04-24", "confirmed", "", "Mueller", "Jonas"),
        )))

    def test_the_finding_points_at_the_first_of_the_rows(self, table_from):
        findings = check_duplicate_guests(table_from(stays(
            ("201", "2026-04-15", "2026-04-19", "confirmed", "l@example.com", "Garcia", "Lucia"),
            ("202", "2026-04-20", "2026-04-24", "confirmed", "l@example.com", "Garcia", "L."),
        )))
        assert findings[0].row == 2


class TestReferenceLists:
    def test_a_room_outside_the_list_is_an_error(self, table_from):
        findings = check_reference(
            table_from(stays(("999", "2026-04-15", "2026-04-19"))),
            "room", {"201", "202"}, CHECK_UNKNOWN_ROOM,
        )
        assert findings and findings[0].severity is Severity.ERROR
        assert "Room '999'" in findings[0].message

    def test_a_rate_code_outside_the_list_is_an_error(self, table_from):
        findings = check_reference(
            table_from(stays(("201", "2026-04-15", "2026-04-19"))),
            "rate_code", {"NRF"}, CHECK_UNKNOWN_RATE,
        )
        assert "Rate code 'BAR'" in messages(findings)

    def test_the_same_unknown_value_is_reported_once(self, table_from):
        table = table_from(stays(
            ("999", "2026-04-15", "2026-04-19"),
            ("999", "2026-04-20", "2026-04-24"),
        ))
        findings = check_reference(table, "room", {"201"}, CHECK_UNKNOWN_ROOM)
        assert len(findings) == 1

    def test_case_does_not_make_a_value_unknown(self, table_from):
        findings = check_reference(
            table_from(stays(("201", "2026-04-15", "2026-04-19"))),
            "rate_code", {"bar"}, CHECK_UNKNOWN_RATE,
        )
        assert not findings

    def test_no_list_means_no_check(self, table_from):
        table = table_from(stays(("999", "2026-04-15", "2026-04-19")))
        assert not check_reference(table, "room", set(), CHECK_UNKNOWN_ROOM)
