"""Command line entry point: ``python -m pmscheck <file>``."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .checks.dates import DateOrder
from .errors import MigrationCheckError
from .report import DEFAULT_MAX_EXAMPLES, exit_code, render
from .runner import check_file, load_reference


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pms-migration-check",
        description=(
            "Check a property management system export before importing it. "
            "Reads the file, writes nothing, and tells you what would be wrong "
            "tomorrow morning."
        ),
        epilog=(
            "Exit code 0 means the file passed the threshold set by --fail-on, "
            "1 means it did not, and 2 means the file could not be read."
        ),
    )
    parser.add_argument("file", help="the export to check (.csv, .tsv or .xlsx)")
    parser.add_argument(
        "--rooms",
        metavar="FILE",
        help="list of rooms that exist in the target system, one per line",
    )
    parser.add_argument(
        "--rate-codes",
        metavar="FILE",
        help="list of rate codes configured in the target system, one per line",
    )
    parser.add_argument(
        "--date-order",
        choices=[DateOrder.DMY, DateOrder.MDY, DateOrder.ISO],
        help=(
            "force the date order instead of deducing it. Use this once the source "
            "system has confirmed which it is."
        ),
    )
    parser.add_argument(
        "--format",
        default="text",
        choices=["text", "markdown", "json"],
        help="text for a person, markdown for a ticket, json for a pipeline",
    )
    parser.add_argument(
        "--fail-on",
        default="error",
        choices=["error", "warning", "info"],
        help="the severity that makes this exit non-zero (default: error)",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=DEFAULT_MAX_EXAMPLES,
        metavar="N",
        help=f"examples shown per check (default: {DEFAULT_MAX_EXAMPLES})",
    )
    parser.add_argument(
        "--max-nights",
        type=int,
        default=365,
        metavar="N",
        help="stays longer than this are flagged as a probable typo (default: 365)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        rooms = load_reference(args.rooms) if args.rooms else None
        rate_codes = load_reference(args.rate_codes) if args.rate_codes else None
        report = check_file(
            args.file,
            rooms=rooms,
            rate_codes=rate_codes,
            date_order=args.date_order,
            max_nights=args.max_nights,
        )
    except MigrationCheckError as error:
        print(f"pms-migration-check: {error}", file=sys.stderr)
        return 2

    print(render(report, args.format, args.max_examples))
    return exit_code(report, args.fail_on)


if __name__ == "__main__":
    raise SystemExit(main())
