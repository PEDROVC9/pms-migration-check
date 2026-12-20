"""Date checks, including the one that matters most: which number is the day.

A date column of ``03/04/2026`` is not a date. It is either 3 April or 4 March
depending on who wrote it, and nothing in the file says which. Guessing is how
a migration moves a hundred arrivals by a month without raising a single
error, so this module refuses to guess and says so instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from ..findings import Finding, Severity

CHECK_DATE_FORMAT = "date-format"
CHECK_DATE_VALUE = "date-value"
CHECK_STAY_LENGTH = "stay-length"

# Day and month in unknown order, with a two- or four-digit year last.
_NUMERIC = re.compile(r"^(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{2}|\d{4})$")
# Year first: unambiguous by construction, which is why ISO 8601 exists.
_ISO = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})")

_TEXTUAL_FORMATS = (
    "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y",
    "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
)

# A plausible window for hotel reservations. Outside it, the year is a typo:
# 2062 and 1026 are both one keystroke away from 2026. The upper edge moves
# with the clock rather than being frozen at a constant, because a tool whose
# idea of "too far ahead" was fixed in the year it was written starts lying
# the moment it is old.
MIN_YEAR = 2000
YEARS_AHEAD = 5


def default_max_year(today: date | None = None) -> int:
    return (today or date.today()).year + YEARS_AHEAD


class DateOrder:
    """How a column orders its parts."""

    ISO = "iso"            # 2026-04-03
    DMY = "dmy"            # 03/04/2026 -> 3 April
    MDY = "mdy"            # 03/04/2026 -> 4 March
    AMBIGUOUS = "ambiguous"
    CONTRADICTORY = "contradictory"
    UNKNOWN = "unknown"


@dataclass
class ColumnAnalysis:
    """What a scan of one date column concluded."""

    column: str
    order: str
    day_first_evidence: str | None = None
    month_first_evidence: str | None = None
    unparseable: list[tuple[int, str]] = field(default_factory=list)

    @property
    def resolved(self) -> bool:
        return self.order in {DateOrder.ISO, DateOrder.DMY, DateOrder.MDY}


def analyse_column(values: list[str], rows: list[int], column: str) -> ColumnAnalysis:
    """Decide, from the column as a whole, which part is the day.

    One row cannot settle it; the column can. A single value with a first part
    above 12 proves the whole column is day-first, because a month above 12
    does not exist. Finding evidence for both orders in one column is worse
    than finding none: the export was stitched together from two sources.
    """

    analysis = ColumnAnalysis(column=column, order=DateOrder.UNKNOWN)
    seen_iso = False
    seen_numeric = False
    seen_textual = False

    for row_number, raw in zip(rows, values):
        value = (raw or "").strip()
        if not value:
            continue

        if _ISO.match(value):
            seen_iso = True
            continue

        match = _NUMERIC.match(value)
        if match:
            seen_numeric = True
            first, second = int(match.group(1)), int(match.group(2))
            if first > 12 and analysis.day_first_evidence is None:
                analysis.day_first_evidence = value
            if second > 12 and analysis.month_first_evidence is None:
                analysis.month_first_evidence = value
            continue

        if _parse_textual(value) is not None:
            seen_textual = True
            continue

        analysis.unparseable.append((row_number, value))

    if analysis.day_first_evidence and analysis.month_first_evidence:
        analysis.order = DateOrder.CONTRADICTORY
    elif analysis.day_first_evidence:
        analysis.order = DateOrder.DMY
    elif analysis.month_first_evidence:
        analysis.order = DateOrder.MDY
    elif seen_numeric:
        analysis.order = DateOrder.AMBIGUOUS
    elif seen_iso or seen_textual:
        analysis.order = DateOrder.ISO
    return analysis


def _parse_textual(value: str) -> date | None:
    for fmt in _TEXTUAL_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def parse_date(value: str, order: str) -> date | None:
    """Parse one value under a decided order. None if it cannot be parsed."""

    value = (value or "").strip()
    if not value:
        return None

    iso = _ISO.match(value)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None

    textual = _parse_textual(value)
    if textual is not None:
        return textual

    match = _NUMERIC.match(value)
    if match:
        first, second, year_part = (int(g) for g in match.groups())
        year = year_part + 2000 if year_part < 100 else year_part
        if order == DateOrder.MDY:
            month, day = first, second
        else:
            day, month = first, second
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


@dataclass
class ParsedDates:
    """Dates the later checks can rely on, by spreadsheet row number."""

    arrivals: dict[int, date] = field(default_factory=dict)
    departures: dict[int, date] = field(default_factory=dict)
    arrival_order: str = DateOrder.UNKNOWN
    departure_order: str = DateOrder.UNKNOWN

    def nights(self, row: int) -> int | None:
        arrival, departure = self.arrivals.get(row), self.departures.get(row)
        if arrival is None or departure is None:
            return None
        return (departure - arrival).days


def _format_findings(analysis: ColumnAnalysis, header: str) -> list[Finding]:
    findings: list[Finding] = []

    if analysis.order == DateOrder.CONTRADICTORY:
        findings.append(Finding(
            check=CHECK_DATE_FORMAT,
            severity=Severity.ERROR,
            message=(
                f"Column '{header}' mixes two date formats: {analysis.day_first_evidence} "
                f"can only be day-first, {analysis.month_first_evidence} can only be "
                f"month-first. The file was built from more than one source and every "
                f"date in it is unsafe. Re-export it."
            ),
            column=header,
        ))
    elif analysis.order == DateOrder.AMBIGUOUS:
        findings.append(Finding(
            check=CHECK_DATE_FORMAT,
            severity=Severity.WARNING,
            message=(
                f"Column '{header}' is ambiguous: every day in it is 12 or lower, so "
                f"nothing in the file says whether 03/04/2026 is 3 April or 4 March. "
                f"Confirm the order with the source system before importing, and pass "
                f"--date-order to check it under that assumption."
            ),
            column=header,
        ))

    for row_number, value in analysis.unparseable:
        findings.append(Finding(
            check=CHECK_DATE_VALUE,
            severity=Severity.ERROR,
            message=f"'{value}' is not a date this tool can read.",
            row=row_number,
            column=header,
            value=value,
        ))
    return findings


def check_dates(
    table,
    forced_order: str | None = None,
    max_nights: int = 365,
    max_year: int | None = None,
):
    """Run every date check. Returns the findings and the parsed dates."""

    findings: list[Finding] = []
    parsed = ParsedDates()
    rows = list(table.row_numbers)
    upper_year = max_year or default_max_year()

    for canonical, attribute in (("arrival", "arrivals"), ("departure", "departures")):
        if not table.has(canonical):
            continue
        header = table.original_header(canonical)
        analysis = analyse_column(table.column(canonical), rows, header)
        findings.extend(_format_findings(analysis, header))

        order = forced_order or (
            analysis.order if analysis.resolved else DateOrder.DMY
        )
        setattr(parsed, f"{canonical}_order", analysis.order)

        store = getattr(parsed, attribute)
        for row_number, raw in zip(rows, table.column(canonical)):
            value = parse_date(raw, order)
            if value is not None:
                store[row_number] = value
                if not MIN_YEAR <= value.year <= upper_year:
                    findings.append(Finding(
                        check=CHECK_DATE_VALUE,
                        severity=Severity.WARNING,
                        message=(
                            f"Year {value.year} is outside {MIN_YEAR}-{upper_year}. "
                            f"Almost always a typo in the year."
                        ),
                        row=row_number,
                        column=header,
                        value=raw,
                    ))

    findings.extend(_check_stays(parsed, max_nights))
    return findings, parsed


def _check_stays(parsed: ParsedDates, max_nights: int) -> list[Finding]:
    findings: list[Finding] = []
    for row_number in sorted(set(parsed.arrivals) & set(parsed.departures)):
        nights = parsed.nights(row_number)
        if nights is None:
            continue
        if nights < 0:
            findings.append(Finding(
                check=CHECK_STAY_LENGTH,
                severity=Severity.ERROR,
                message=(
                    f"Departure is {abs(nights)} day(s) before arrival "
                    f"({parsed.arrivals[row_number]} to {parsed.departures[row_number]})."
                ),
                row=row_number,
            ))
        elif nights == 0:
            findings.append(Finding(
                check=CHECK_STAY_LENGTH,
                severity=Severity.ERROR,
                message=(
                    f"Arrival and departure are the same day "
                    f"({parsed.arrivals[row_number]}), so the stay is zero nights. "
                    f"Most systems refuse this on import, and a day-use booking "
                    f"needs its own handling."
                ),
                row=row_number,
            ))
        elif nights > max_nights:
            findings.append(Finding(
                check=CHECK_STAY_LENGTH,
                severity=Severity.WARNING,
                message=(
                    f"A stay of {nights} nights is longer than the {max_nights}-night "
                    f"threshold. Usually a wrong year in one of the two dates."
                ),
                row=row_number,
            ))
    return findings
