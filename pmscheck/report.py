"""Rendering a report for a person, a pipeline, or a ticket."""

from __future__ import annotations

import json

from .findings import Report, Severity

DEFAULT_MAX_EXAMPLES = 5

_LABEL = {
    Severity.ERROR: "ERROR",
    Severity.WARNING: "WARN ",
    Severity.INFO: "NOTE ",
}


def _summary_line(report: Report) -> str:
    return (
        f"{report.errors} error(s), {report.warnings} warning(s), "
        f"{report.infos} note(s)"
    )


def _verdict(report: Report) -> str:
    if report.errors:
        return (
            f"Do not import. {report.errors} error(s) will put wrong data in the "
            f"target system."
        )
    if report.warnings:
        return (
            f"Importable, but {report.warnings} warning(s) need a decision from "
            f"someone who knows the property."
        )
    return "No problems found. Nothing here blocks the import."


def render_text(report: Report, max_examples: int = DEFAULT_MAX_EXAMPLES) -> str:
    """The console report: grouped by check, worst first, examples capped.

    The cap is the point. One misconfigured column produces a finding per row,
    and a report long enough to scroll is a report nobody reads to the end.
    """

    lines = [
        f"pms-migration-check - {report.source}",
        f"{report.row_count} row(s), {len(report.checks_run)} check(s) run",
        "",
        f"  {_summary_line(report)}",
        "",
    ]

    if not report.findings:
        lines.append(_verdict(report))
        return "\n".join(lines)

    for check, findings in report.by_check().items():
        worst = max(findings, key=lambda f: f.severity.rank).severity
        lines.append(f"{_LABEL[worst]} {check} ({len(findings)})")
        for finding in findings[:max_examples]:
            location = finding.location()
            prefix = "  " if location == "file" else f"  {location}: "
            lines.append(f"{prefix}{finding.message}")
        if len(findings) > max_examples:
            lines.append(f"  ...and {len(findings) - max_examples} more")
        lines.append("")

    lines.append(_verdict(report))
    return "\n".join(lines)


def render_markdown(report: Report, max_examples: int = DEFAULT_MAX_EXAMPLES) -> str:
    """For pasting into a ticket or an email to the property."""

    lines = [
        f"# Migration check - {report.source}",
        "",
        f"**{_summary_line(report)}** over {report.row_count} row(s).",
        "",
        f"{_verdict(report)}",
        "",
    ]
    if not report.findings:
        return "\n".join(lines)

    lines += ["| Severity | Check | Where | What |", "| --- | --- | --- | --- |"]
    for check, findings in report.by_check().items():
        for finding in findings[:max_examples]:
            message = finding.message.replace("|", "\\|")
            lines.append(
                f"| {finding.severity.value} | {check} | {finding.location()} | {message} |"
            )
        if len(findings) > max_examples:
            lines.append(
                f"| {findings[0].severity.value} | {check} | - | "
                f"...and {len(findings) - max_examples} more |"
            )
    return "\n".join(lines)


def render_json(report: Report, max_examples: int | None = None) -> str:
    """Everything, uncapped by default, for another program to read."""

    payload = {
        "source": report.source,
        "rows": report.row_count,
        "checks_run": report.checks_run,
        "summary": {
            "errors": report.errors,
            "warnings": report.warnings,
            "notes": report.infos,
        },
        "verdict": _verdict(report),
        "findings": [
            {
                "check": finding.check,
                "severity": finding.severity.value,
                "row": finding.row,
                "column": finding.column,
                "value": finding.value,
                "message": finding.message,
            }
            for finding in report.findings[:max_examples]
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


RENDERERS = {
    "text": render_text,
    "markdown": render_markdown,
    "json": render_json,
}


def render(report: Report, fmt: str = "text", max_examples: int = DEFAULT_MAX_EXAMPLES) -> str:
    if fmt not in RENDERERS:
        raise ValueError(f"Unknown format '{fmt}'. Use one of: {', '.join(RENDERERS)}.")
    if fmt == "json":
        return render_json(report)
    return RENDERERS[fmt](report, max_examples)


def exit_code(report: Report, fail_on: str = "error") -> int:
    """0 if the file is good enough to import under the chosen threshold.

    A validator that always exits 0 cannot gate anything, so this is what makes
    the tool usable from a pipeline.
    """

    threshold = {"error": Severity.ERROR, "warning": Severity.WARNING,
                 "info": Severity.INFO}[fail_on]
    worst = report.worst()
    if worst is None:
        return 0
    return 1 if worst.rank >= threshold.rank else 0
