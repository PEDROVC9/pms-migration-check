# pms-migration-check

[![tests](https://github.com/PEDROVC9/pms-migration-check/actions/workflows/tests.yml/badge.svg)](https://github.com/PEDROVC9/pms-migration-check/actions/workflows/tests.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![tests: 218](https://img.shields.io/badge/tests-218-success)](tests/)

**Check a property management system export before importing it into a new one.**

A hotel changing PMS exports its reservations to a spreadsheet, and someone
imports that spreadsheet into the new system. The import almost always
succeeds. The problems show up at the front desk a fortnight later: a room
sold twice over the same weekend, an arrival that moved by a month because
`03/04/2026` was read as 4 March, a returning guest who has become two people
because the same address is attached to two spellings of their name.

This reads the file first and says what will be wrong. It changes nothing and
writes nothing.

## Install and run

```bash
pip install -e .
pms-migration-check reservations.csv
```

Or without installing anything:

```bash
python -m pmscheck reservations.csv
```

The tool has **no runtime dependencies** beyond the standard library. That is
deliberate: it is often run on a back-office laptop where installing a
scientific stack is not an option. Excel files need `pip install openpyxl`;
CSV and TSV need nothing.

## What it looks like

```
$ python -m pmscheck examples/reservations_messy.csv --rooms examples/rooms.csv

pms-migration-check - reservations_messy.csv
19 row(s), 6 check(s) run

  14 error(s), 7 warning(s), 1 note(s)

ERROR room-overlap (2)
  row 18, column 'Room No': Room '202' is occupied twice: row 3 (RES-2002,
    2026-04-16 to 2026-04-20) overlaps row 18 (RES-2017, 2026-04-16 to
    2026-04-21) for 4 night(s).
  row 6, column 'Room No': Room '204' is occupied twice: row 5 (RES-2003,
    2026-04-17 to 2026-04-22) overlaps row 6 (2026-04-19 to 2026-04-23)
    for 3 night(s).

ERROR stay-length (2)
  row 7: Departure is 4 day(s) before arrival (2026-04-22 to 2026-04-18).
  row 8: Arrival and departure are the same day (2026-04-20), so the stay is
    zero nights.

ERROR broken-encoding (2)
  row 20, column 'Last Name': Column 'Last Name' holds text with a broken
    encoding: 'MA 1/4 ller' in row 20. The file was written as UTF-8 and read
    back as Windows-1252. Re-export it as UTF-8.

WARN  duplicate-guest (1)
  row 2, column 'E-mail': 'lucia.garcia@example.com' appears under 2 different
    names (lucia garcia, lucia m. garcia) across 2 rows.

Do not import. 14 error(s) will put wrong data in the target system.
```

Row numbers are the ones the person sees in Excel: the header is row 1, so the
first record is row 2. Nobody should have to add one in their head while
reading a report.

## The check that matters most

`03/04/2026` is not a date. It is either 3 April or 4 March, and **nothing in
the file says which**. If every day in the column happens to be 12 or lower,
no amount of staring at the data will settle it, and a migration that guesses
moves a hundred arrivals by a month without raising a single error.

So the tool does not guess. It scans the column as a whole and looks for proof:

| What it finds | What it concludes |
|---|---|
| A first part above 12, like `15/04/2026` | Day first. A month above 12 does not exist. |
| A second part above 12, like `04/15/2026` | Month first, by the same argument. |
| Proof of **both** in one column | The export was stitched together from two sources. Every date in it is unsafe. This is an error, not a warning. |
| Proof of neither | Undecidable. Go and ask the source system, then pass `--date-order`. |

The ambiguous case is the dangerous one precisely because the file looks
perfect. [`examples/reservations_ambiguous.csv`](examples/reservations_ambiguous.csv)
is four clean rows with zero errors, and every date in it is a coin flip.

## Every check

| Check | Severity | What it catches |
|---|---|---|
| `required-columns` | error / warning | No column maps to reservation id, arrival, departure or guest name |
| `duplicate-column` | error | The same header twice, so one of the two would be silently discarded |
| `unknown-columns` | note | A column nobody mapped, carried through unchecked |
| `duplicate-reservation-id` | error | The export ran twice, or two stays share an id |
| `missing-reservation-id` | error | A row that cannot be traced back to the source system |
| `date-format` | error / warning | Ambiguous or self-contradictory date columns |
| `date-value` | error / warning | Values that are not dates, and years that are typos |
| `stay-length` | error / warning | Departure before arrival, zero nights, implausibly long stays |
| `room-overlap` | error | Two live reservations in one room on the same night |
| `room-type-conflict` | warning | One room number described as two different room types |
| `broken-encoding` | error | Guest names written as UTF-8 and read back as Windows-1252 |
| `duplicate-guest` | warning | One address under several names: a profile about to be split |
| `guest-name` | error / warning | An empty last name, or a placeholder like `GUEST` standing in for one |
| `email-format` | error / warning | Malformed addresses, and placeholders like `n/a` that pass a format check |
| `phone-format` | warning / note | Numbers too short to dial, numbers with no country prefix |
| `occupancy-count` | error / warning | Zero adults, negative counts, counts that are not numbers |
| `amount-format` | error / warning | Totals that are not numbers, in either decimal convention |
| `currency-code` | error / warning | Codes outside ISO 4217, and files that mix currencies |
| `status-value` | warning | A status the target system will not recognise |
| `unknown-room` | error | A room that does not exist in the target system |
| `unknown-rate-code` | error | A rate code that is not configured yet |

Checks whose columns are missing are skipped rather than failed. A file with
no rate code column has no rate code problem, and reporting one would bury the
problems it does have.

## The other check nobody expects

A hotel in Spain exports its guest list as UTF-8. Someone opens it in a tool
that assumes Windows-1252. Every accented name comes out as mush, and the file
is still perfectly valid CSV with the right number of columns. Imported as it
stands, the property now has a guest called something that is not their name,
on their key card and on their invoice.

Repairing that after the import means touching every accented name in the
database. Catching it before costs one re-export, so the tool looks for the
byte signatures that damage leaves behind and reports the column, not every
row: when one value is mojibake, the whole file was read wrong, and four
hundred findings saying so is one finding said badly.

## Options

```
pms-migration-check FILE [options]

  --rooms FILE          rooms that exist in the target system, one per line
  --rate-codes FILE     rate codes configured in the target system
  --date-order {dmy,mdy,iso}
                        force the order instead of deducing it
  --format {text,markdown,json}
                        text for a person, markdown for a ticket, json for a pipeline
  --fail-on {error,warning,info}
                        the severity that makes this exit non-zero (default: error)
  --max-examples N      examples shown per check (default: 5)
  --max-nights N        stays longer than this are a probable typo (default: 365)
```

Exit codes are `0` if the file passed the `--fail-on` threshold, `1` if it did
not, and `2` if the file could not be read at all. That is what lets it gate a
migration pipeline rather than just print at one.

## Reading whatever the hotel actually sends

No two systems name their columns the same way, and the person running the
migration rarely gets to choose the export. Headers are matched after
normalisation, so all of these arrive as the same field:

```
Check-In Date    check in date    CHECKIN_DATE    CheckInDate    Arrival
```

Also handled, because each one has silently broken a real import somewhere:
the byte-order mark Excel writes at the start of a CSV on Windows, semicolons
as separators from Spanish and French Excel, `1.020,50` and `1,020.50` as the
same amount, and dates that Excel handed back as timestamps.

## Design notes

**Back-to-back stays are not overlaps.** A guest leaving on the 19th and
another arriving on the 19th share a date and no night. Treating that as a
clash would bury the real ones under every normal turnover in the file.

**Cancellations release the room.** A cancelled or no-show reservation cannot
clash with anything, so it is left out of the occupancy check.

**A broken row is reported once.** A reservation whose departure precedes its
arrival is a date error; it does not also go into the overlap check under a
second name.

**Examples are kept honest by the tests.** The clean file must produce zero
findings and the messy file must trip every check it was built to trip. A
README showing output that nobody re-runs drifts away from the tool within a
release or two, so the build breaks instead.

**Severity means consequence, not crash.** An error means the import will put
wrong data in the target system. A reservation running backwards in time loads
happily into most systems and is found weeks later by a receptionist.

## What a review of the first version found

Three things, all of which passed in silence. Worth writing down, because a
validator that says nothing is indistinguishable from a file that is fine:

1. **The same header twice lost a column.** An export joined from two queries
   arrives with `Status` in two places. The columns were kept in a dictionary
   keyed by header, so the second quietly replaced the first: a reservation
   read as cancelled when it was confirmed. Both are now kept, and the repeat
   is reported rather than resolved, because nothing in the file says which
   one the target system should receive.
2. **Broken encodings were not checked at all.** Added, with the reasoning
   above.
3. **The test suite only passed from the repository root.** It used relative
   paths to the example files, so it was green from one directory and red from
   every other, including the first clone anyone makes of it.

## Tests

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt -e .
.venv/Scripts/python.exe -m pytest
```

On Linux and macOS, `.venv/bin/python` instead of `.venv/Scripts/python.exe`.

218 tests, run on Linux and Windows against Python 3.11 and 3.13 on every
push. Both operating systems on purpose: they disagree about line endings and
about what a console can print, and a report that raises `UnicodeEncodeError`
on a Spanish Windows console is a report nobody can run.

## Licence

MIT. See [`LICENSE`](LICENSE).
