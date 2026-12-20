"""Rendering: the part that decides whether the report gets read or skimmed."""

from __future__ import annotations

import json

import pytest

from pmscheck.findings import Finding, Report, Severity
from pmscheck.report import exit_code, render, render_json, render_markdown, render_text


def report_with(*findings: Finding, rows: int = 10) -> Report:
    report = Report(source="export.csv", row_count=rows)
    report.checks_run = ["structure", "dates"]
    report.extend(list(findings))
    return report


def finding(check="demo", severity=Severity.ERROR, row=2, message="Something is wrong."):
    return Finding(check=check, severity=severity, message=message, row=row, column="Col")


class TestCounting:
    def test_counts_split_by_severity(self):
        report = report_with(
            finding(severity=Severity.ERROR),
            finding(severity=Severity.WARNING),
            finding(severity=Severity.WARNING),
            finding(severity=Severity.INFO),
        )
        assert (report.errors, report.warnings, report.infos) == (1, 2, 1)

    def test_the_worst_severity_wins(self):
        assert report_with(
            finding(severity=Severity.INFO), finding(severity=Severity.ERROR)
        ).worst() is Severity.ERROR

    def test_a_clean_report_has_no_worst(self):
        assert report_with().worst() is None

    def test_checks_are_ordered_by_their_worst_finding(self):
        report = report_with(
            finding(check="quiet", severity=Severity.INFO),
            finding(check="loud", severity=Severity.ERROR),
        )
        assert list(report.by_check()) == ["loud", "quiet"]


class TestTextReport:
    def test_a_clean_file_says_so_plainly(self):
        text = render_text(report_with())
        assert "No problems found" in text

    def test_errors_make_the_verdict_a_refusal(self):
        assert "Do not import" in render_text(report_with(finding()))

    def test_warnings_alone_leave_the_file_importable(self):
        text = render_text(report_with(finding(severity=Severity.WARNING)))
        assert "Importable, but" in text

    def test_examples_are_capped_per_check(self):
        report = report_with(*[finding(row=n) for n in range(2, 20)])
        text = render_text(report, max_examples=5)
        assert "...and 13 more" in text

    def test_the_cap_does_not_fire_below_the_limit(self):
        text = render_text(report_with(finding(), finding()), max_examples=5)
        assert "more" not in text.split("Do not import")[0]

    def test_the_location_is_the_spreadsheet_row(self):
        assert "row 2, column 'Col'" in render_text(report_with(finding()))

    def test_a_file_level_finding_has_no_row(self):
        whole_file = Finding(check="c", severity=Severity.ERROR, message="Bad file.")
        assert whole_file.location() == "file"

    def test_the_output_is_ascii_so_a_windows_console_can_print_it(self):
        # A report that raises UnicodeEncodeError on a Spanish Windows console
        # is a report nobody can run.
        render_text(report_with(finding())).encode("ascii")


class TestJsonReport:
    def test_the_payload_parses(self):
        payload = json.loads(render_json(report_with(finding())))
        assert payload["summary"]["errors"] == 1
        assert payload["findings"][0]["row"] == 2

    def test_json_is_not_capped_the_way_the_console_is(self):
        report = report_with(*[finding(row=n) for n in range(2, 30)])
        assert len(json.loads(render_json(report))["findings"]) == 28

    def test_the_verdict_travels_with_the_data(self):
        assert "Do not import" in json.loads(render_json(report_with(finding())))["verdict"]


class TestMarkdownReport:
    def test_a_table_is_produced(self):
        text = render_markdown(report_with(finding()))
        assert "| Severity | Check | Where | What |" in text

    def test_pipes_in_a_message_do_not_break_the_table(self):
        text = render_markdown(report_with(finding(message="a | b")))
        assert r"a \| b" in text

    def test_a_clean_report_has_no_table(self):
        assert "| Severity" not in render_markdown(report_with())


class TestDispatch:
    @pytest.mark.parametrize("fmt", ["text", "markdown", "json"])
    def test_every_format_renders(self, fmt):
        assert render(report_with(finding()), fmt)

    def test_an_unknown_format_is_refused_by_name(self):
        with pytest.raises(ValueError, match="Unknown format 'xml'"):
            render(report_with(), "xml")


class TestExitCode:
    def test_a_clean_file_exits_zero(self):
        assert exit_code(report_with()) == 0

    def test_an_error_exits_one(self):
        assert exit_code(report_with(finding())) == 1

    def test_warnings_pass_the_default_threshold(self):
        assert exit_code(report_with(finding(severity=Severity.WARNING))) == 0

    def test_a_stricter_threshold_fails_on_warnings(self):
        report = report_with(finding(severity=Severity.WARNING))
        assert exit_code(report, fail_on="warning") == 1

    def test_the_strictest_threshold_fails_on_notes(self):
        report = report_with(finding(severity=Severity.INFO))
        assert exit_code(report, fail_on="info") == 1
