"""Checks that need more than one row to see.

These are the ones worth running a tool for. A human reading an export row by
row will catch a malformed email and will never catch two reservations sitting
in room 204 on the same night, because the two rows are four hundred apart.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ..findings import Finding, Severity
from .fields import is_inactive

CHECK_ROOM_OVERLAP = "room-overlap"
CHECK_DUPLICATE_GUEST = "duplicate-guest"
CHECK_UNKNOWN_ROOM = "unknown-room"
CHECK_UNKNOWN_RATE = "unknown-rate-code"
CHECK_ROOM_TYPE = "room-type-conflict"


def check_occupancy(table, parsed) -> list[Finding]:
    """Two active reservations in one room on the same night.

    Arrival and departure bound a half-open interval: a guest leaving on the
    4th and another arriving on the 4th share a date but not a night, and
    flagging that would bury the real clashes under every back-to-back stay in
    the file.
    """

    if not table.has("room"):
        return []

    rows = list(table.row_numbers)
    rooms = table.column("room")
    statuses = table.column("status") if table.has("status") else [""] * len(rows)
    identifiers = (
        table.column("reservation_id")
        if table.has("reservation_id")
        else [""] * len(rows)
    )

    by_room: dict[str, list[tuple[int, object, object, str]]] = defaultdict(list)
    for row_number, room, status, identifier in zip(rows, rooms, statuses, identifiers):
        key = room.strip()
        if not key or is_inactive(status):
            continue
        arrival = parsed.arrivals.get(row_number)
        departure = parsed.departures.get(row_number)
        if arrival is None or departure is None or departure <= arrival:
            continue
        by_room[key].append((row_number, arrival, departure, identifier.strip()))

    findings: list[Finding] = []
    for room in sorted(by_room):
        stays = sorted(by_room[room], key=lambda stay: (stay[1], stay[0]))
        for index, (row_number, arrival, departure, identifier) in enumerate(stays):
            for other_row, other_arrival, other_departure, other_id in stays[index + 1:]:
                if other_arrival >= departure:
                    break  # sorted by arrival, so nothing later can overlap
                nights = (min(departure, other_departure) - other_arrival).days
                findings.append(Finding(
                    check=CHECK_ROOM_OVERLAP,
                    severity=Severity.ERROR,
                    message=(
                        f"Room '{room}' is occupied twice: row {row_number} "
                        f"({_label(identifier)}{arrival} to {departure}) overlaps row "
                        f"{other_row} ({_label(other_id)}{other_arrival} to "
                        f"{other_departure}) for {nights} night(s)."
                    ),
                    row=other_row,
                    column=table.original_header("room"),
                    value=room,
                ))
    return findings


def _label(identifier: str) -> str:
    return f"{identifier}, " if identifier else ""


def check_duplicate_guests(table) -> list[Finding]:
    """One guest, two profiles.

    The same address spelled under two names is how a loyalty history gets
    split in half during a migration, and it is invisible unless something
    groups the file by address.
    """

    if not (table.has("email") and table.has("last_name")):
        return []

    rows = list(table.row_numbers)
    by_email: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for row_number, email, last, first in zip(
        rows,
        table.column("email"),
        table.column("last_name"),
        table.column("first_name") if table.has("first_name") else [""] * len(rows),
    ):
        address = email.strip().lower()
        if not address or "@" not in address:
            continue
        by_email[address].append((row_number, _normalise_name(f"{first} {last}")))

    findings: list[Finding] = []
    for address in sorted(by_email):
        entries = by_email[address]
        names = {name for _, name in entries if name}
        if len(names) > 1:
            first_row = min(row for row, _ in entries)
            findings.append(Finding(
                check=CHECK_DUPLICATE_GUEST,
                severity=Severity.WARNING,
                message=(
                    f"'{address}' appears under {len(names)} different names "
                    f"({', '.join(sorted(names))}) across {len(entries)} rows. Either "
                    f"one guest has duplicate profiles, or a shared address is "
                    f"attached to several people. Merge before importing, not after."
                ),
                row=first_row,
                column=table.original_header("email"),
                value=address,
            ))
    return findings


def _normalise_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def check_room_types(table) -> list[Finding]:
    """One room number described as two different room types.

    Room 204 cannot be a double and a suite. Either the property renumbered
    its rooms and the export spans both schemes, or two systems were merged
    without reconciling them. Imported as it stands, the room ends up with
    whichever type the last row happened to carry, and it is priced wrong
    from then on.
    """

    if not (table.has("room") and table.has("room_type")):
        return []

    seen: dict[str, dict[str, int]] = defaultdict(dict)
    for row_number, room, room_type in zip(
        table.row_numbers, table.column("room"), table.column("room_type")
    ):
        key, value = room.strip(), room_type.strip()
        if key and value:
            seen[key].setdefault(value.upper(), row_number)

    return [
        Finding(
            check=CHECK_ROOM_TYPE,
            severity=Severity.WARNING,
            message=(
                f"Room '{room}' is described as {len(types)} different room types "
                f"({', '.join(sorted(types))}). Only one of them can be right."
            ),
            row=min(types.values()),
            column=table.original_header("room_type"),
            value=room,
        )
        for room, types in sorted(seen.items())
        if len(types) > 1
    ]


def check_reference(table, canonical: str, allowed: set[str], check: str) -> list[Finding]:
    """Values that must exist in the target system before the import runs."""

    if not table.has(canonical) or not allowed:
        return []

    permitted = {value.strip().lower() for value in allowed}
    header = table.original_header(canonical)
    reported: dict[str, int] = {}
    for row_number, raw in zip(table.row_numbers, table.column(canonical)):
        value = raw.strip()
        if value and value.lower() not in permitted and value not in reported:
            reported[value] = row_number

    noun = "room" if canonical == "room" else "rate code"
    return [
        Finding(
            check=check,
            severity=Severity.ERROR,
            message=(
                f"{noun.capitalize()} '{value}' is not in the reference list. It has "
                f"to exist in the target system before the import, or every "
                f"reservation using it fails."
            ),
            row=row_number,
            column=header,
            value=value,
        )
        for value, row_number in sorted(reported.items(), key=lambda item: item[1])
    ]
