"""Reading the export file, and working out which column is which.

No two property management systems name their columns the same way, and the
person running a migration rarely gets to choose the export. Rejecting a file
because its arrival column is called ``CheckInDate`` would make the tool
useless on the first real file it ever sees, so the names are matched against
a list of what systems actually emit.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .errors import EmptyFileError, FileFormatError

# The canonical name -> the header spellings seen in the wild. Compared after
# normalisation, so "Check-In Date", "check in date" and "CHECKIN_DATE" all
# arrive here as "check_in_date".
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "reservation_id": (
        "reservation_id", "reservation", "reservation_no", "reservation_number",
        "res_id", "res_no", "booking_id", "booking_no", "booking_reference",
        "confirmation_number", "confirmation_no", "conf_no", "folio", "id",
    ),
    "arrival": (
        "arrival", "arrival_date", "arrivaldate", "check_in", "checkin",
        "check_in_date", "checkin_date", "from_date", "start_date", "date_from",
    ),
    "departure": (
        "departure", "departure_date", "departuredate", "check_out", "checkout",
        "check_out_date", "checkout_date", "to_date", "end_date", "date_to",
    ),
    "room": (
        "room", "room_no", "room_number", "roomnumber", "room_id", "unit",
        "unit_number", "apartment",
    ),
    "room_type": (
        "room_type", "roomtype", "room_category", "category", "unit_type",
    ),
    "last_name": (
        "last_name", "lastname", "surname", "guest_last_name", "family_name",
        "apellido", "apellidos",
    ),
    "first_name": (
        "first_name", "firstname", "given_name", "guest_first_name", "name",
        "nombre",
    ),
    "email": ("email", "e_mail", "email_address", "guest_email", "correo"),
    "phone": (
        "phone", "telephone", "phone_number", "mobile", "guest_phone",
        "telefono",
    ),
    "adults": ("adults", "adult", "pax", "no_of_adults", "num_adults"),
    "children": ("children", "child", "kids", "no_of_children", "num_children"),
    "rate_code": ("rate_code", "ratecode", "rate", "rate_plan", "plan_code"),
    "total_amount": (
        "total_amount", "total", "amount", "total_price", "price", "revenue",
        "grand_total",
    ),
    "currency": ("currency", "currency_code", "ccy"),
    "status": ("status", "reservation_status", "booking_status", "state"),
}

# Reversed once at import, so matching a header is a dict lookup.
_ALIAS_TO_CANONICAL: dict[str, str] = {
    alias: canonical
    for canonical, aliases in COLUMN_ALIASES.items()
    for alias in aliases
}


def normalise_header(header: str) -> str:
    """Lowercase, trim, split camel case, and collapse punctuation to underscores.

    Three things that each break matching on their own:

    - a BOM, which a CSV written by Excel on Windows starts with, and which
      otherwise makes the first column match no alias at all;
    - camel case, because an export produced by an API rather than by a
      spreadsheet writes ``CheckInDate`` with nothing to split on;
    - every spelling of a separator, since the same field arrives as
      ``Check-In Date``, ``check in date`` and ``CHECKIN_DATE``.
    """

    cleaned = header.replace("\ufeff", "").strip()
    cleaned = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", cleaned).lower()
    cleaned = re.sub(r"[^a-z0-9]+", "_", cleaned)
    return cleaned.strip("_")


def canonical_name(header: str) -> str | None:
    """The canonical column name for a header, or None if it is unknown."""

    return _ALIAS_TO_CANONICAL.get(normalise_header(header))


@dataclass(frozen=True)
class Table:
    """The file, with the row numbers a person sees in a spreadsheet.

    ``rows`` are keyed by canonical name where one was recognised and by the
    normalised header otherwise, so an unrecognised column is still available
    to a check rather than being dropped on the floor.

    ``mapping`` is a sequence of pairs rather than a dict because a real export
    can carry the same header twice, and a dict would quietly keep one of them.
    """

    source: str
    headers: tuple[str, ...]
    mapping: tuple[tuple[str, str], ...]
    rows: tuple[dict[str, str], ...]
    duplicate_headers: tuple[str, ...] = ()

    @property
    def mapped_names(self) -> set[str]:
        return {mapped for _, mapped in self.mapping}

    @property
    def row_numbers(self) -> tuple[int, ...]:
        """Spreadsheet row numbers: the header is row 1, so records start at 2."""

        return tuple(range(2, 2 + len(self.rows)))

    def column(self, canonical: str) -> list[str]:
        return [row.get(canonical, "") for row in self.rows]

    def has(self, canonical: str) -> bool:
        return canonical in self.mapped_names

    def original_header(self, canonical: str) -> str:
        for original, mapped in self.mapping:
            if mapped == canonical:
                return original
        return canonical


def _build(source: str, headers: list[str], raw_rows: list[list[str]]) -> Table:
    """Turn raw rows into a Table, keeping every column.

    Two columns that map to the same field is not a theoretical case: an
    export joined from two queries arrives with ``Status`` twice. Storing both
    under one key would keep whichever came last and lose the other without
    saying so, so the repeats are suffixed and recorded for the structure
    check to report.
    """

    mapping: list[tuple[str, str]] = []
    keys: list[str] = []
    seen: dict[str, int] = {}
    duplicates: list[str] = []

    for header in headers:
        canonical = canonical_name(header)
        key = canonical or normalise_header(header) or "column"
        if key in seen:
            seen[key] += 1
            duplicates.append(header)
            key = f"{key}__{seen[key]}"
        else:
            seen[key] = 1
        mapping.append((header, key))
        keys.append(key)

    rows: list[dict[str, str]] = []
    for raw in raw_rows:
        row: dict[str, str] = {}
        for index, key in enumerate(keys):
            value = raw[index] if index < len(raw) else ""
            row[key] = "" if value is None else str(value).strip()
        rows.append(row)

    if not rows:
        raise EmptyFileError(
            f"{source} has a header row but no records. Nothing to check: "
            f"confirm the export actually ran."
        )

    return Table(
        source=source,
        headers=tuple(headers),
        mapping=tuple(mapping),
        rows=tuple(rows),
        duplicate_headers=tuple(duplicates),
    )


def _sniff_delimiter(sample: str) -> str:
    """Guess the separator, defaulting to a comma.

    Spanish and French Excel installations write CSV with semicolons, which is
    the single most common reason a file looks like it has one giant column.
    """

    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def load_csv(path: Path) -> Table:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(8192)
        handle.seek(0)
        reader = csv.reader(handle, delimiter=_sniff_delimiter(sample))
        try:
            headers = next(reader)
        except StopIteration:
            raise EmptyFileError(f"{path.name} is empty.") from None
        raw_rows = [row for row in reader if any(str(cell).strip() for cell in row)]
    return _build(path.name, headers, raw_rows)


def load_xlsx(path: Path) -> Table:
    try:
        from openpyxl import load_workbook
    except ImportError:  # pragma: no cover - depends on the environment
        raise FileFormatError(
            f"{path.name} is an Excel file and openpyxl is not installed. "
            f"Install it with 'pip install openpyxl', or save the sheet as CSV."
        ) from None

    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    try:
        header_row = next(rows)
    except StopIteration:
        raise EmptyFileError(f"{path.name} is empty.") from None

    headers = [str(cell) if cell is not None else "" for cell in header_row]
    raw_rows = [
        [_excel_cell(cell) for cell in row]
        for row in rows
        if any(cell is not None and str(cell).strip() for cell in row)
    ]
    workbook.close()
    return _build(path.name, headers, raw_rows)


def _excel_cell(value: object) -> str:
    """Render a cell the way the file would read as CSV.

    Excel hands back a datetime for a date cell, and str() on it appends a
    midnight timestamp that the date checks would then have to strip.
    """

    if value is None:
        return ""
    if hasattr(value, "isoformat") and hasattr(value, "year"):
        text = value.isoformat()
        return text[:10] if text.endswith("T00:00:00") or len(text) > 10 else text
    return str(value)


def load(path: str | Path) -> Table:
    """Read an export file. CSV, TSV and XLSX; anything else is refused."""

    path = Path(path)
    if not path.exists():
        raise FileFormatError(f"{path} does not exist.")

    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv", ".txt"}:
        return load_csv(path)
    if suffix in {".xlsx", ".xlsm"}:
        return load_xlsx(path)
    if suffix == ".xls":
        raise FileFormatError(
            "Legacy .xls files are not supported. Open it and save as .xlsx or CSV."
        )
    raise FileFormatError(f"Cannot read '{suffix}' files. Use CSV or XLSX.")
