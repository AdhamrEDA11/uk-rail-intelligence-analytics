"""Pin the typing and formatting rules to values observed in the committed data.

Run: python3 tests/test_transforms.py   (no test framework needed)
Every expected value below was read out of Raw_Data/railway.csv and
Clean_Data/Railway_Cleaned.csv, not chosen.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rail_rebuild import transforms as t  # noqa: E402

CASES_TIME = [
    ("0:02:01", "12:02:01 AM"),
    ("0:00:00", "12:00:00 AM"),
    ("0:30:00", "12:30:00 AM"),
    ("9:45:00", "9:45:00 AM"),
    ("11:00:00", "11:00:00 AM"),
    ("12:00:00", "12:00:00 PM"),
    ("12:41:11", "12:41:11 PM"),
    ("13:30:00", "1:30:00 PM"),
    ("19:51:27", "7:51:27 PM"),
    ("23:00:36", "11:00:36 PM"),
    ("23:40:00", "11:40:00 PM"),
]

CASES_DATE = [
    ("1/1/2024", "1/1/2024"),
    ("12/8/2023", "12/8/2023"),
    ("12/16/2023", "12/16/2023"),
    ("4/30/2024", "4/30/2024"),
]

CASES_YESNO = [("Yes", True), ("No", False)]


def main() -> int:
    failures = 0
    for raw, expected in CASES_TIME:
        got = t.format_time_legacy(t.parse_time(raw))
        if got != expected:
            print(f"FAIL time {raw!r}: expected {expected!r}, got {got!r}")
            failures += 1
    for raw, expected in CASES_DATE:
        got = t.format_date_legacy(t.parse_date(raw))
        if got != expected:
            print(f"FAIL date {raw!r}: expected {expected!r}, got {got!r}")
            failures += 1
    for raw, expected in CASES_YESNO:
        got = t.parse_yesno(raw)
        if got != expected:
            print(f"FAIL yes/no {raw!r}: expected {expected}, got {got}")
            failures += 1

    # empty stays empty in both directions
    if t.parse_time("") is not None or t.format_time_legacy(None) != "":
        print("FAIL empty time")
        failures += 1
    if t.parse_date("") is not None or t.format_date_legacy(None) != "":
        print("FAIL empty date")
        failures += 1

    # booleans render the way the committed CSV renders them
    if t.format_bool_legacy(True) != "TRUE" or t.format_bool_legacy(False) != "FALSE":
        print("FAIL bool formatting")
        failures += 1

    # a bad value must raise, never be silently coerced
    for bad, fn in [("13/45/2024", t.parse_date), ("25:00:00", t.parse_time), ("maybe", t.parse_yesno)]:
        try:
            fn(bad)
        except t.TransformError:
            pass
        else:
            print(f"FAIL {bad!r} was accepted by {fn.__name__}")
            failures += 1

    # the column spec must still match the raw file's headers
    expected_headers = [
        "Transaction ID", "Date of Purchase", "Time of Purchase", "Purchase Type",
        "Payment Method", "Railcard", "Ticket Class", "Ticket Type", "Price",
        "Departure Station", "Arrival Destination", "Date of Journey",
        "Departure Time", "Arrival Time", "Actual Arrival Time", "Journey Status",
        "Reason for Delay", "Refund Request",
    ]
    if [c[0] for c in t.COLUMNS] != expected_headers:
        print("FAIL column spec no longer matches the raw file headers")
        failures += 1
    if len(t.CSV_HEADERS) != 20:
        print(f"FAIL expected 20 CSV columns, spec has {len(t.CSV_HEADERS)}")
        failures += 1

    total = len(CASES_TIME) + len(CASES_DATE) + len(CASES_YESNO) + 6
    if failures:
        print(f"\n{failures} of {total} checks failed")
        return 1
    print(f"all {total} transform checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
