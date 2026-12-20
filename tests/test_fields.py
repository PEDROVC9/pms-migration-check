"""Value checks: what a target system rejects, and what it silently accepts."""

from __future__ import annotations

import pytest

from conftest import checks, messages
from pmscheck.checks.fields import (
    CHECK_AMOUNT,
    CHECK_CURRENCY,
    CHECK_EMAIL,
    CHECK_NAME,
    CHECK_OCCUPANCY_COUNT,
    CHECK_PHONE,
    CHECK_STATUS,
    _clean_amount,
    check_fields,
    is_inactive,
    normalise_status,
)
from pmscheck.findings import Severity

HEADER = (
    "Confirmation No,Last Name,First Name,E-mail,Phone,Check-In Date,"
    "Check-Out Date,Room No,Adults,Children,Total,Currency,Status"
)
BASE = {
    "id": "RES-1", "last": "Garcia", "first": "Lucia",
    "email": "lucia@example.com", "phone": "+34 600 111 222",
    "arrival": "2026-04-03", "departure": "2026-04-07", "room": "201",
    "adults": "2", "children": "0", "total": "840.00", "currency": "EUR",
    "status": "confirmed",
}


def one_row(**overrides) -> str:
    values = {**BASE, **overrides}
    return HEADER + "\n" + ",".join(
        str(values[key]) for key in
        ["id", "last", "first", "email", "phone", "arrival", "departure",
         "room", "adults", "children", "total", "currency", "status"]
    )


class TestEmail:
    @pytest.mark.parametrize(
        "address",
        ["lucia@example.com", "a.b+tag@sub.example.co.uk", "x_y@example-hotel.es"],
    )
    def test_valid_addresses_pass(self, table_from, address):
        assert CHECK_EMAIL not in checks(check_fields(table_from(one_row(email=address))))

    @pytest.mark.parametrize(
        "address", ["rossi(at)example.it", "no-at-sign", "two@@example.com", "a@b"]
    )
    def test_malformed_addresses_are_errors(self, table_from, address):
        findings = check_fields(table_from(one_row(email=address)))
        email = [f for f in findings if f.check == CHECK_EMAIL]
        assert email and email[0].severity is Severity.ERROR

    @pytest.mark.parametrize("address", ["n/a", "none", "test@test.com", "a@a.com"])
    def test_placeholders_are_warnings_not_errors(self, table_from, address):
        # They are well-formed, so a format check waves them through. They are
        # also not addresses, and the guest is unreachable after check-out.
        findings = check_fields(table_from(one_row(email=address)))
        email = [f for f in findings if f.check == CHECK_EMAIL]
        assert email and email[0].severity is Severity.WARNING

    def test_an_empty_address_is_not_a_finding(self, table_from):
        assert CHECK_EMAIL not in checks(check_fields(table_from(one_row(email=""))))


class TestPhone:
    def test_too_few_digits_to_dial(self, table_from):
        findings = check_fields(table_from(one_row(phone="123")))
        phone = [f for f in findings if f.check == CHECK_PHONE]
        assert phone and "only 3 digits" in phone[0].message

    def test_a_national_number_is_a_note_not_a_problem(self, table_from):
        findings = check_fields(table_from(one_row(phone="600111222")))
        phone = [f for f in findings if f.check == CHECK_PHONE]
        assert phone and phone[0].severity is Severity.INFO

    def test_an_international_number_passes(self, table_from):
        assert CHECK_PHONE not in checks(
            check_fields(table_from(one_row(phone="+34 600 111 222")))
        )


class TestNames:
    def test_an_empty_last_name_is_an_error(self, table_from):
        findings = check_fields(table_from(one_row(last="")))
        assert [f for f in findings if f.check == CHECK_NAME][0].severity is Severity.ERROR

    @pytest.mark.parametrize("name", ["n/a", "GUEST", "test", "-"])
    def test_placeholder_names_are_warnings(self, table_from, name):
        findings = check_fields(table_from(one_row(last=name)))
        assert [f for f in findings if f.check == CHECK_NAME][0].severity is Severity.WARNING


class TestCounts:
    def test_zero_adults_is_an_error(self, table_from):
        findings = check_fields(table_from(one_row(adults="0")))
        assert "Zero adults" in messages(findings)

    def test_a_negative_count_is_an_error(self, table_from):
        findings = check_fields(table_from(one_row(children="-1")))
        count = [f for f in findings if f.check == CHECK_OCCUPANCY_COUNT]
        assert count and count[0].severity is Severity.ERROR

    def test_a_count_that_is_not_a_number_is_an_error(self, table_from):
        findings = check_fields(table_from(one_row(adults="two")))
        assert "not a whole number" in messages(findings)

    def test_an_absurd_count_is_a_warning(self, table_from):
        findings = check_fields(table_from(one_row(adults="40")))
        count = [f for f in findings if f.check == CHECK_OCCUPANCY_COUNT]
        assert count and count[0].severity is Severity.WARNING

    def test_zero_children_is_normal(self, table_from):
        assert CHECK_OCCUPANCY_COUNT not in checks(
            check_fields(table_from(one_row(children="0")))
        )


class TestAmounts:
    @pytest.mark.parametrize(
        "written,expected",
        [
            ("840.00", 840.0),
            ("840,00", 840.0),
            ("1.020,50", 1020.5),
            ("1,020.50", 1020.5),
            ("EUR 1.020,50", 1020.5),
            ("1020", 1020.0),
            ("-50.00", -50.0),
        ],
    )
    def test_both_decimal_conventions_are_read(self, written, expected):
        # The same chain exports 1.020,50 from Spain and 1,020.50 from the UK,
        # and both land in the same migration.
        assert _clean_amount(written) == pytest.approx(expected)

    @pytest.mark.parametrize("written", ["N/A", "", "   ", "pending"])
    def test_what_is_not_a_number_returns_nothing(self, written):
        assert _clean_amount(written) is None

    def test_a_non_numeric_total_is_an_error(self, table_from):
        findings = check_fields(table_from(one_row(total="N/A")))
        amount = [f for f in findings if f.check == CHECK_AMOUNT]
        assert amount and amount[0].severity is Severity.ERROR

    def test_a_negative_total_is_a_warning(self, table_from):
        findings = check_fields(table_from(one_row(total="-120.00")))
        amount = [f for f in findings if f.check == CHECK_AMOUNT]
        assert amount and amount[0].severity is Severity.WARNING


class TestCurrency:
    def test_an_unknown_code_is_an_error(self, table_from):
        findings = check_fields(table_from(one_row(currency="EU")))
        assert "not an ISO 4217" in messages(findings)

    def test_a_known_code_passes(self, table_from):
        assert CHECK_CURRENCY not in checks(check_fields(table_from(one_row(currency="GBP"))))

    def test_lowercase_is_accepted(self, table_from):
        assert CHECK_CURRENCY not in checks(check_fields(table_from(one_row(currency="eur"))))

    def test_a_file_mixing_currencies_is_flagged_once(self, table_from):
        text = one_row() + "\n" + one_row(id="RES-2", currency="GBP").split("\n")[1]
        findings = check_fields(table_from(text))
        mixed = [f for f in findings if "mixes 2 currencies" in f.message]
        assert len(mixed) == 1


class TestStatus:
    @pytest.mark.parametrize(
        "raw,expected",
        [("Checked Out", "checked_out"), ("NO-SHOW", "no_show"), (" confirmed ", "confirmed")],
    )
    def test_statuses_are_normalised_before_comparison(self, raw, expected):
        assert normalise_status(raw) == expected

    @pytest.mark.parametrize("raw", ["cancelled", "CANCELED", "No Show", "no_show"])
    def test_a_cancelled_reservation_no_longer_holds_a_room(self, raw):
        assert is_inactive(raw)

    @pytest.mark.parametrize("raw", ["confirmed", "checked_in", "tentative"])
    def test_a_live_reservation_still_holds_its_room(self, raw):
        assert not is_inactive(raw)

    def test_an_unknown_status_is_reported_once_per_value(self, table_from):
        text = one_row(status="RESERVED")
        text += "\n" + one_row(id="RES-2", status="RESERVED").split("\n")[1]
        findings = check_fields(table_from(text))
        assert len([f for f in findings if f.check == CHECK_STATUS]) == 1

    def test_an_empty_status_is_reported_per_row(self, table_from):
        findings = check_fields(table_from(one_row(status="")))
        assert "will have to assume one" in messages(findings)


class TestSkipping:
    def test_a_column_that_is_absent_produces_no_findings(self, table_from):
        table = table_from(
            "Confirmation No,Last Name,Check-In Date,Check-Out Date\n"
            "RES-1,Garcia,2026-04-03,2026-04-07"
        )
        found = checks(check_fields(table))
        assert not found & {CHECK_EMAIL, CHECK_PHONE, CHECK_CURRENCY, CHECK_AMOUNT}
