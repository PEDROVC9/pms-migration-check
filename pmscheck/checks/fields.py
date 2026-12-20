"""Value-level checks: the fields a target system will reject or silently mangle."""

from __future__ import annotations

import re

from ..findings import Finding, Severity

CHECK_EMAIL = "email-format"
CHECK_PHONE = "phone-format"
CHECK_OCCUPANCY_COUNT = "occupancy-count"
CHECK_AMOUNT = "amount-format"
CHECK_CURRENCY = "currency-code"
CHECK_STATUS = "status-value"
CHECK_NAME = "guest-name"
CHECK_ENCODING = "broken-encoding"

# Deliberately permissive. A validator that rejects valid addresses costs more
# than one that lets a rare oddity through: the first blocks a real guest, the
# second shows up in a bounce report.
_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
_PLACEHOLDER_EMAILS = {
    "n/a", "na", "none", "null", "-", "noemail", "no@email.com",
    "noemail@noemail.com", "test@test.com", "a@a.com", "x@x.com",
}

CURRENCIES = {
    "EUR", "USD", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF",
    "RON", "BGN", "HRK", "ISK", "TRY", "RUB", "UAH", "CAD", "AUD", "NZD",
    "JPY", "CNY", "HKD", "SGD", "KRW", "INR", "THB", "IDR", "MYR", "PHP",
    "AED", "SAR", "QAR", "ILS", "ZAR", "BRL", "MXN", "ARS", "CLP", "COP",
    "PEN", "MAD", "EGP",
}

# The states a reservation is in, across the systems that name them differently.
STATUSES = {
    "confirmed", "definite", "guaranteed", "tentative", "provisional",
    "pending", "waitlist", "option",
    "checked_in", "in_house", "arrived",
    "checked_out", "departed", "completed",
    "cancelled", "canceled", "no_show", "noshow",
}
# Reservations that no longer occupy a room, so they cannot clash with another.
INACTIVE_STATUSES = {"cancelled", "canceled", "no_show", "noshow"}

MAX_ADULTS = 20
MAX_CHILDREN = 15

# The signature of text that was written as UTF-8 and read back as Windows-1252.
# "Garcia" with an accent becomes "GarcA-a"-shaped mush, and it imports looking
# exactly like that. Spanish, French and German guest names make this the most
# common silent corruption in a hotel migration, and nothing about the file
# looks wrong: it parses, it has the right number of columns, and the name is
# simply not the guest's name any more.
_MOJIBAKE = re.compile(
    "[\u00c3\u00c2][\u0080-\u00bf]"      # C3/C2 followed by a continuation byte
    "|\u00e2\u20ac"                        # the "a-euro" opening of a smart quote
    "|\u00ef\u00bb\u00bf"                 # a byte order mark that landed mid-text
)
# Columns where a corrupted value reaches a guest: on a key card, on an invoice,
# in an email greeting.
_TEXT_COLUMNS = ("last_name", "first_name", "room_type", "rate_code")


def normalise_status(value: str) -> str:
    return re.sub(r"[^a-z]+", "_", (value or "").strip().lower()).strip("_")


def is_inactive(value: str) -> bool:
    return normalise_status(value) in INACTIVE_STATUSES


def check_fields(table) -> list[Finding]:
    findings: list[Finding] = []
    rows = list(table.row_numbers)

    if table.has("email"):
        findings.extend(_check_email(table, rows))
    if table.has("phone"):
        findings.extend(_check_phone(table, rows))
    if table.has("last_name"):
        findings.extend(_check_names(table, rows))
    for column, limit in (("adults", MAX_ADULTS), ("children", MAX_CHILDREN)):
        if table.has(column):
            findings.extend(_check_count(table, rows, column, limit))
    if table.has("total_amount"):
        findings.extend(_check_amount(table, rows))
    if table.has("currency"):
        findings.extend(_check_currency(table, rows))
    if table.has("status"):
        findings.extend(_check_status(table, rows))
    findings.extend(_check_encoding(table, rows))
    return findings


def _check_encoding(table, rows) -> list[Finding]:
    """Find text that survived the export but not the encoding.

    Reported per column rather than per row: when one value is mojibake the
    whole file was read with the wrong encoding, and a finding on every
    accented name would be four hundred lines saying one thing.
    """

    findings: list[Finding] = []
    for canonical in _TEXT_COLUMNS:
        if not table.has(canonical):
            continue
        header = table.original_header(canonical)
        damaged = [
            (row_number, value)
            for row_number, value in zip(rows, table.column(canonical))
            if value and _MOJIBAKE.search(value)
        ]
        if not damaged:
            continue
        first_row, first_value = damaged[0]
        findings.append(Finding(
            check=CHECK_ENCODING,
            severity=Severity.ERROR,
            message=(
                f"Column '{header}' holds text with a broken encoding: "
                f"'{first_value}' in row {first_row}, and {len(damaged)} value(s) "
                f"like it. The file was written as UTF-8 and read back as "
                f"Windows-1252. Re-export it as UTF-8; repairing it by hand after "
                f"the import means touching every accented name in the property."
            ),
            row=first_row,
            column=header,
            value=first_value,
        ))
    return findings


def _check_email(table, rows) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header("email")
    for row_number, raw in zip(rows, table.column("email")):
        value = raw.strip()
        if not value:
            continue
        if value.lower() in _PLACEHOLDER_EMAILS:
            findings.append(Finding(
                check=CHECK_EMAIL, severity=Severity.WARNING,
                message=(
                    f"'{value}' is a placeholder, not an address. It will import as a "
                    f"real one and the guest will be unreachable."
                ),
                row=row_number, column=header, value=value,
            ))
        elif not _EMAIL.match(value):
            findings.append(Finding(
                check=CHECK_EMAIL, severity=Severity.ERROR,
                message=f"'{value}' is not a valid email address.",
                row=row_number, column=header, value=value,
            ))
    return findings


def _check_phone(table, rows) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header("phone")
    for row_number, raw in zip(rows, table.column("phone")):
        value = raw.strip()
        if not value:
            continue
        digits = re.sub(r"\D", "", value)
        if len(digits) < 6:
            findings.append(Finding(
                check=CHECK_PHONE, severity=Severity.WARNING,
                message=f"'{value}' has only {len(digits)} digits and cannot be dialled.",
                row=row_number, column=header, value=value,
            ))
        elif not value.startswith("+"):
            findings.append(Finding(
                check=CHECK_PHONE, severity=Severity.INFO,
                message=(
                    f"'{value}' has no country prefix. Guests arrive from everywhere, "
                    f"and a national number is unusable once they have left."
                ),
                row=row_number, column=header, value=value,
            ))
    return findings


def _check_names(table, rows) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header("last_name")
    for row_number, raw in zip(rows, table.column("last_name")):
        value = raw.strip()
        if not value:
            findings.append(Finding(
                check=CHECK_NAME, severity=Severity.ERROR,
                message="Guest last name is empty.",
                row=row_number, column=header,
            ))
        elif value.lower() in {"n/a", "na", "none", "null", "-", "guest", "test"}:
            findings.append(Finding(
                check=CHECK_NAME, severity=Severity.WARNING,
                message=f"'{value}' is a placeholder name, not a guest.",
                row=row_number, column=header, value=value,
            ))
    return findings


def _check_count(table, rows, column: str, limit: int) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header(column)
    for row_number, raw in zip(rows, table.column(column)):
        value = raw.strip()
        if not value:
            continue
        try:
            number = int(float(value))
        except ValueError:
            findings.append(Finding(
                check=CHECK_OCCUPANCY_COUNT, severity=Severity.ERROR,
                message=f"'{value}' is not a whole number of {column}.",
                row=row_number, column=header, value=value,
            ))
            continue
        if number < 0:
            findings.append(Finding(
                check=CHECK_OCCUPANCY_COUNT, severity=Severity.ERROR,
                message=f"{column} is negative ({number}).",
                row=row_number, column=header, value=value,
            ))
        elif column == "adults" and number == 0:
            findings.append(Finding(
                check=CHECK_OCCUPANCY_COUNT, severity=Severity.ERROR,
                message=(
                    "Zero adults. Most systems refuse the row, and the ones that do "
                    "not will price it at zero."
                ),
                row=row_number, column=header, value=value,
            ))
        elif number > limit:
            findings.append(Finding(
                check=CHECK_OCCUPANCY_COUNT, severity=Severity.WARNING,
                message=f"{number} {column} in one reservation is above the {limit} threshold.",
                row=row_number, column=header, value=value,
            ))
    return findings


def _check_amount(table, rows) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header("total_amount")
    for row_number, raw in zip(rows, table.column("total_amount")):
        value = raw.strip()
        if not value:
            continue
        cleaned = _clean_amount(value)
        if cleaned is None:
            findings.append(Finding(
                check=CHECK_AMOUNT, severity=Severity.ERROR,
                message=(
                    f"'{value}' is not a number. Currency symbols and thousands "
                    f"separators have to go before the import."
                ),
                row=row_number, column=header, value=value,
            ))
        elif cleaned < 0:
            findings.append(Finding(
                check=CHECK_AMOUNT, severity=Severity.WARNING,
                message=f"Amount is negative ({value}). Correct for a refund, wrong for a stay.",
                row=row_number, column=header, value=value,
            ))
    return findings


def _clean_amount(value: str) -> float | None:
    """Read a number written the way a hotel writes it.

    ``1.234,56`` and ``1,234.56`` are the same amount in different countries,
    and both turn up in the same migration when the chain has properties in
    two of them. The last separator in the string is the decimal one.
    """

    text = re.sub(r"[^\d,.\-]", "", value).strip()
    if not text:
        return None
    last_comma, last_dot = text.rfind(","), text.rfind(".")
    if last_comma > last_dot:
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _check_currency(table, rows) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header("currency")
    seen: set[str] = set()
    for row_number, raw in zip(rows, table.column("currency")):
        value = raw.strip().upper()
        if not value:
            continue
        seen.add(value)
        if value not in CURRENCIES:
            findings.append(Finding(
                check=CHECK_CURRENCY, severity=Severity.ERROR,
                message=f"'{value}' is not an ISO 4217 currency code.",
                row=row_number, column=header, value=value,
            ))
    if len(seen & CURRENCIES) > 1:
        findings.append(Finding(
            check=CHECK_CURRENCY, severity=Severity.WARNING,
            message=(
                f"The file mixes {len(seen & CURRENCIES)} currencies "
                f"({', '.join(sorted(seen & CURRENCIES))}). Confirm the target property "
                f"is configured for all of them before importing amounts."
            ),
            column=header,
        ))
    return findings


def _check_status(table, rows) -> list[Finding]:
    findings: list[Finding] = []
    header = table.original_header("status")
    unknown: dict[str, int] = {}
    for row_number, raw in zip(rows, table.column("status")):
        value = normalise_status(raw)
        if not value:
            findings.append(Finding(
                check=CHECK_STATUS, severity=Severity.WARNING,
                message="Status is empty, so the import will have to assume one.",
                row=row_number, column=header,
            ))
        elif value not in STATUSES:
            unknown.setdefault(raw.strip(), row_number)
    for value, row_number in unknown.items():
        findings.append(Finding(
            check=CHECK_STATUS, severity=Severity.WARNING,
            message=(
                f"'{value}' is not a status this tool recognises. Map it to one the "
                f"target system knows, or it will arrive as the default."
            ),
            row=row_number, column=header, value=value,
        ))
    return findings
