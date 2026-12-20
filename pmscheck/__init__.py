"""Check a property management system export before importing it.

The tool answers one question: if this file is loaded into the new system
tonight, what will be wrong tomorrow morning? It does not fix anything and it
does not write to the file.
"""

from .errors import EmptyFileError, FileFormatError, MigrationCheckError
from .findings import Finding, Report, Severity
from .loader import Table, load
from .runner import check_file, load_reference

__version__ = "1.0.0"

__all__ = [
    "check_file",
    "load",
    "load_reference",
    "Finding",
    "Report",
    "Severity",
    "Table",
    "MigrationCheckError",
    "FileFormatError",
    "EmptyFileError",
    "__version__",
]
