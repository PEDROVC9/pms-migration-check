"""Checks on the shape of the file, before any value is looked at."""

from __future__ import annotations

from ..findings import Finding, Severity
from ..loader import COLUMN_ALIASES

CHECK_REQUIRED_COLUMNS = "required-columns"
CHECK_UNKNOWN_COLUMNS = "unknown-columns"
CHECK_DUPLICATE_ID = "duplicate-reservation-id"
CHECK_MISSING_ID = "missing-reservation-id"
CHECK_DUPLICATE_COLUMN = "duplicate-column"

# Without these four there is no reservation: who, where, from when, to when.
REQUIRED = ("reservation_id", "arrival", "departure", "last_name")
# Useful, and their absence is worth saying out loud rather than discovering
# halfway through the import.
RECOMMENDED = ("room", "room_type", "adults", "status")


def check_structure(table) -> list[Finding]:
    findings: list[Finding] = []
    present = table.mapped_names

    for column in REQUIRED:
        if column not in present:
            findings.append(Finding(
                check=CHECK_REQUIRED_COLUMNS,
                severity=Severity.ERROR,
                message=(
                    f"No column maps to '{column}'. The checks that depend on it "
                    f"cannot run, and no import will produce a usable reservation "
                    f"without it."
                ),
                column=column,
            ))

    for column in RECOMMENDED:
        if column not in present:
            findings.append(Finding(
                check=CHECK_REQUIRED_COLUMNS,
                severity=Severity.WARNING,
                message=(
                    f"No column maps to '{column}'. Not fatal, but the target system "
                    f"will fall back to a default for every row."
                ),
                column=column,
            ))

    for header in table.duplicate_headers:
        findings.append(Finding(
            check=CHECK_DUPLICATE_COLUMN,
            severity=Severity.ERROR,
            message=(
                f"Column '{header}' appears more than once. Only the first is "
                f"checked and the rest are carried through under a suffixed name, "
                f"because there is no way to tell which one the target system "
                f"should receive. Decide which to keep and re-export."
            ),
            column=header,
        ))

    known = set(COLUMN_ALIASES)
    for original, mapped in table.mapping:
        if mapped not in known:
            findings.append(Finding(
                check=CHECK_UNKNOWN_COLUMNS,
                severity=Severity.INFO,
                message=(
                    f"Column '{original}' was not recognised and is carried through "
                    f"unchecked. If it holds something the target system needs, map "
                    f"it by hand."
                ),
                column=original,
            ))

    findings.extend(_check_ids(table))
    return findings


def _check_ids(table) -> list[Finding]:
    if not table.has("reservation_id"):
        return []

    findings: list[Finding] = []
    header = table.original_header("reservation_id")
    first_seen: dict[str, int] = {}

    for row_number, value in zip(table.row_numbers, table.column("reservation_id")):
        identifier = value.strip()
        if not identifier:
            findings.append(Finding(
                check=CHECK_MISSING_ID,
                severity=Severity.ERROR,
                message=(
                    "Reservation id is empty. Without it the row cannot be matched "
                    "back to the source system when something goes wrong."
                ),
                row=row_number,
                column=header,
            ))
            continue

        if identifier in first_seen:
            findings.append(Finding(
                check=CHECK_DUPLICATE_ID,
                severity=Severity.ERROR,
                message=(
                    f"Reservation id '{identifier}' already appears in row "
                    f"{first_seen[identifier]}. Either the export ran twice or two "
                    f"different stays share an id; both import badly."
                ),
                row=row_number,
                column=header,
                value=identifier,
            ))
        else:
            first_seen[identifier] = row_number
    return findings
