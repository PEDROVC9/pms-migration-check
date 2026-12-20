"""Errors raised when the file cannot be read at all."""

from __future__ import annotations


class MigrationCheckError(Exception):
    """Base class, so a caller can catch everything this package raises."""


class FileFormatError(MigrationCheckError):
    """The file is not a format this tool can open."""


class EmptyFileError(MigrationCheckError):
    """The file opened but holds no rows to check."""
