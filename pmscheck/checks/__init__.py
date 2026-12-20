"""The individual checks. Run them through :func:`pmscheck.runner.check_file`."""

from .dates import check_dates
from .fields import check_fields
from .occupancy import (
    check_duplicate_guests,
    check_occupancy,
    check_reference,
    check_room_types,
)
from .structure import check_structure

__all__ = [
    "check_dates",
    "check_fields",
    "check_duplicate_guests",
    "check_occupancy",
    "check_reference",
    "check_room_types",
    "check_structure",
]
