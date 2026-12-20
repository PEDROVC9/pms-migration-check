"""What a check reports, and how findings are collected."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field


class Severity(enum.Enum):
    """How much a finding should stop you.

    ERROR means the import will produce wrong data, not that it will crash.
    A reservation whose departure precedes its arrival loads happily into most
    systems and is found weeks later by a receptionist.
    """

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        return {"error": 2, "warning": 1, "info": 0}[self.value]


@dataclass(frozen=True)
class Finding:
    """One problem, pointing at the place a human can look at.

    ``row`` is the spreadsheet row number as the person sees it in Excel:
    the header is row 1, so the first record is row 2. Reporting a zero-based
    index here is a small cruelty that makes the report slower to act on.
    """

    check: str
    severity: Severity
    message: str
    row: int | None = None
    column: str | None = None
    value: str | None = None

    def location(self) -> str:
        if self.row is None:
            return "file"
        if self.column is None:
            return f"row {self.row}"
        return f"row {self.row}, column '{self.column}'"


@dataclass
class Report:
    """Everything the checks found, in the order they found it."""

    source: str
    row_count: int = 0
    findings: list[Finding] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)

    def add(self, finding: Finding) -> None:
        self.findings.append(finding)

    def extend(self, findings: list[Finding]) -> None:
        self.findings.extend(findings)

    def count(self, severity: Severity) -> int:
        return sum(1 for f in self.findings if f.severity is severity)

    @property
    def errors(self) -> int:
        return self.count(Severity.ERROR)

    @property
    def warnings(self) -> int:
        return self.count(Severity.WARNING)

    @property
    def infos(self) -> int:
        return self.count(Severity.INFO)

    def worst(self) -> Severity | None:
        if not self.findings:
            return None
        return max((f.severity for f in self.findings), key=lambda s: s.rank)

    def by_check(self) -> dict[str, list[Finding]]:
        """Findings grouped by check, checks ordered by their worst finding.

        Grouping matters more than it looks: one broken column produces one
        finding per row, and an ungrouped report of 4.000 lines gets skimmed
        and then ignored.
        """

        groups: dict[str, list[Finding]] = {}
        for finding in self.findings:
            groups.setdefault(finding.check, []).append(finding)
        return dict(
            sorted(
                groups.items(),
                key=lambda item: (
                    -max(f.severity.rank for f in item[1]),
                    item[0],
                ),
            )
        )
