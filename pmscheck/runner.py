"""Runs every check over one file and returns a single report."""

from __future__ import annotations

from pathlib import Path

from .checks.dates import check_dates
from .checks.fields import check_fields
from .checks.occupancy import (
    CHECK_UNKNOWN_RATE,
    CHECK_UNKNOWN_ROOM,
    check_duplicate_guests,
    check_occupancy,
    check_reference,
    check_room_types,
)
from .checks.structure import check_structure
from .findings import Report
from .loader import load

CHECK_NAMES = (
    "structure",
    "dates",
    "fields",
    "occupancy",
    "duplicate-guests",
    "reference",
)


def load_reference(path: str | Path) -> set[str]:
    """Read a one-column list of rooms or rate codes.

    Takes the first column and ignores the rest, because the list usually
    arrives as a wider export that someone was asked to send over.
    """

    table = load(path)
    first_key = next(iter(table.rows[0]))
    return {row[first_key].strip() for row in table.rows if row[first_key].strip()}


def check_file(
    path: str | Path,
    *,
    rooms: set[str] | None = None,
    rate_codes: set[str] | None = None,
    date_order: str | None = None,
    max_nights: int = 365,
    max_year: int | None = None,
) -> Report:
    """Open the file, run every applicable check, and collect the findings.

    Checks whose columns are missing are skipped rather than failed: a file
    with no rate code column has no rate code problem, and reporting one would
    bury the problems it does have.
    """

    table = load(path)
    report = Report(source=table.source, row_count=len(table.rows))

    report.extend(check_structure(table))
    report.checks_run.append("structure")

    date_findings, parsed = check_dates(table, date_order, max_nights, max_year)
    report.extend(date_findings)
    report.checks_run.append("dates")

    report.extend(check_fields(table))
    report.checks_run.append("fields")

    report.extend(check_occupancy(table, parsed))
    report.extend(check_room_types(table))
    report.checks_run.append("occupancy")

    report.extend(check_duplicate_guests(table))
    report.checks_run.append("duplicate-guests")

    if rooms:
        report.extend(check_reference(table, "room", rooms, CHECK_UNKNOWN_ROOM))
    if rate_codes:
        report.extend(
            check_reference(table, "rate_code", rate_codes, CHECK_UNKNOWN_RATE)
        )
    if rooms or rate_codes:
        report.checks_run.append("reference")

    return report
