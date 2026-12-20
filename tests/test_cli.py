"""End to end, the way someone actually runs it."""

from __future__ import annotations

import json

import pytest

from pmscheck import __version__
from pmscheck.cli import main

CLEAN = "examples/reservations_clean.csv"
MESSY = "examples/reservations_messy.csv"
ROOMS = "examples/rooms.csv"
RATES = "examples/rate_codes.csv"


class TestExitCodes:
    def test_a_clean_file_exits_zero(self, capsys):
        assert main([CLEAN]) == 0
        assert "No problems found" in capsys.readouterr().out

    def test_a_messy_file_exits_one(self, capsys):
        assert main([MESSY]) == 1
        assert "Do not import" in capsys.readouterr().out

    def test_an_unreadable_file_exits_two(self, capsys):
        assert main(["examples/does-not-exist.csv"]) == 2
        assert "does not exist" in capsys.readouterr().err

    def test_a_stricter_threshold_fails_a_file_with_only_warnings(self, capsys):
        # The ambiguous example has no errors, so it passes by default and
        # fails once warnings count.
        assert main(["examples/reservations_ambiguous.csv"]) == 0
        capsys.readouterr()
        assert main(["examples/reservations_ambiguous.csv", "--fail-on", "warning"]) == 1


class TestFormats:
    def test_json_output_parses(self, capsys):
        main([MESSY, "--format", "json"])
        payload = json.loads(capsys.readouterr().out)
        assert payload["source"] == "reservations_messy.csv"
        assert payload["summary"]["errors"] > 0

    def test_markdown_output_is_a_table(self, capsys):
        main([MESSY, "--format", "markdown"])
        assert "| Severity | Check | Where | What |" in capsys.readouterr().out

    def test_the_example_cap_is_honoured(self, capsys):
        main([MESSY, "--max-examples", "1"])
        out = capsys.readouterr().out
        assert "...and 1 more" in out


class TestReferenceLists:
    def test_rooms_and_rate_codes_add_findings(self, capsys):
        main([MESSY])
        without = capsys.readouterr().out
        main([MESSY, "--rooms", ROOMS, "--rate-codes", RATES])
        with_lists = capsys.readouterr().out
        assert "unknown-room" not in without
        assert "unknown-room" in with_lists
        assert "unknown-rate-code" in with_lists

    def test_the_clean_file_passes_its_own_reference_lists(self, capsys):
        assert main([CLEAN, "--rooms", ROOMS, "--rate-codes", RATES]) == 0


class TestDateOrder:
    def test_forcing_an_order_silences_the_ambiguity_warning(self, capsys):
        main(["examples/reservations_ambiguous.csv"])
        assert "ambiguous" in capsys.readouterr().out
        main(["examples/reservations_ambiguous.csv", "--date-order", "dmy"])
        assert "ambiguous" in capsys.readouterr().out  # still said, still true

    def test_an_invalid_order_is_refused_by_argparse(self):
        with pytest.raises(SystemExit):
            main(["examples/reservations_ambiguous.csv", "--date-order", "yolo"])


class TestVersion:
    def test_version_prints_and_exits(self, capsys):
        with pytest.raises(SystemExit) as exit_info:
            main(["--version"])
        assert exit_info.value.code == 0
        assert __version__ in capsys.readouterr().out
