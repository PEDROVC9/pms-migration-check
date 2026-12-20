"""Shared fixtures. Keeps the tests about behaviour, not about file plumbing."""

from __future__ import annotations

from pathlib import Path

import pytest

from pmscheck.loader import load

EXAMPLES = Path(__file__).parent / "examples"


@pytest.fixture
def write_csv(tmp_path):
    """Write CSV text to a temporary file and return its path."""

    def _write(text: str, name: str = "export.csv") -> Path:
        path = tmp_path / name
        path.write_text(text.strip() + "\n", encoding="utf-8")
        return path

    return _write


@pytest.fixture
def table_from(write_csv):
    """Load CSV text straight into a Table."""

    def _table(text: str, name: str = "export.csv"):
        return load(write_csv(text, name))

    return _table


@pytest.fixture
def examples() -> Path:
    return EXAMPLES


def messages(findings) -> str:
    """Every message joined, for asserting that something was said."""

    return " | ".join(f.message for f in findings)


def checks(findings) -> set[str]:
    return {f.check for f in findings}
