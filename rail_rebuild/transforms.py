"""Typing rules for the raw file, and the legacy CSV formatting rules.

Every rule here is derived from the committed data, not invented:
the raw file stores M/D/YYYY dates, 24-hour H:MM:SS times, an integer Price,
'Yes'/'No' refunds and a literal 'None' railcard. The committed
Railway_Cleaned.csv stores the same dates, 12-hour times with AM/PM, and
TRUE/FALSE refunds. Both directions are pinned by tests/test_transforms.py.
"""
from __future__ import annotations

import datetime as dt

# (header in Raw_Data/railway.csv, column name in the database, kind)
COLUMNS: list[tuple[str, str, str]] = [
    ("Transaction ID", "Transaction_ID", "text"),
    ("Date of Purchase", "Date_of_Purchase", "date"),
    ("Time of Purchase", "Time_of_Purchase", "time"),
    ("Purchase Type", "Purchase_Type", "text"),
    ("Payment Method", "Payment_Method", "text"),
    ("Railcard", "Railcard", "text"),
    ("Ticket Class", "Ticket_Class", "text"),
    ("Ticket Type", "Ticket_Type", "text"),
    ("Price", "Price", "int"),
    ("Departure Station", "Departure_Station", "text"),
    ("Arrival Destination", "Arrival_Destination", "text"),
    ("Date of Journey", "Date_of_Journey", "date"),
    ("Departure Time", "Departure_Time", "time"),
    ("Arrival Time", "Arrival_Time", "time"),
    ("Actual Arrival Time", "Actual_Arrival_Time", "time"),
    ("Journey Status", "Journey_Status", "text"),
    ("Reason for Delay", "Reason_for_Delay", "text"),
    ("Refund Request", "Refund_Request", "yesno"),
]

DB_COLUMNS = [db for _, db, _ in COLUMNS]

# The two columns the committed CSV carries but no code ever produced or reads.
DERIVED_DATE_COLUMNS = ("Journey_Date_Clean", "Purchase_Date_Clean")

CSV_HEADERS = DB_COLUMNS + list(DERIVED_DATE_COLUMNS)


class TransformError(ValueError):
    """A raw value that does not fit the documented format."""


def parse_date(value: str) -> dt.date | None:
    """'12/8/2023' -> date(2023, 12, 8). Empty -> None."""
    value = value.strip()
    if not value:
        return None
    try:
        month, day, year = (int(part) for part in value.split("/"))
        return dt.date(year, month, day)
    except (ValueError, TypeError) as exc:
        raise TransformError(f"not a M/D/YYYY date: {value!r}") from exc


def parse_time(value: str) -> dt.time | None:
    """'11:00:00' -> time(11, 0). '0:02:01' -> time(0, 2, 1). Empty -> None."""
    value = value.strip()
    if not value:
        return None
    try:
        hour, minute, second = (int(part) for part in value.split(":"))
        return dt.time(hour, minute, second)
    except (ValueError, TypeError) as exc:
        raise TransformError(f"not a 24-hour H:MM:SS time: {value!r}") from exc


def parse_yesno(value: str) -> bool:
    value = value.strip()
    if value == "Yes":
        return True
    if value == "No":
        return False
    raise TransformError(f"not Yes/No: {value!r}")


def parse_int(value: str) -> int | None:
    value = value.strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise TransformError(f"not an integer: {value!r}") from exc


PARSERS = {
    "text": lambda v: v if v != "" else None,
    "date": parse_date,
    "time": parse_time,
    "int": parse_int,
    "yesno": lambda v: v.strip(),  # kept as the original text; typed in the working copy
}


def format_date_legacy(value: dt.date | None) -> str:
    """date(2024, 1, 1) -> '1/1/2024' (no zero padding, US order)."""
    if value is None:
        return ""
    return f"{value.month}/{value.day}/{value.year}"


def format_time_legacy(value: dt.time | None) -> str:
    """time(13, 30) -> '1:30:00 PM'. Midnight -> '12:00:00 AM'."""
    if value is None:
        return ""
    hour12 = value.hour % 12 or 12
    suffix = "AM" if value.hour < 12 else "PM"
    return f"{hour12}:{value.minute:02d}:{value.second:02d} {suffix}"


def format_bool_legacy(value: bool | None) -> str:
    if value is None:
        return ""
    return "TRUE" if value else "FALSE"


def format_value_legacy(value) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return format_date_legacy(value.date())
    if isinstance(value, dt.date):
        return format_date_legacy(value)
    if isinstance(value, dt.time):
        return format_time_legacy(value)
    if isinstance(value, bool):
        return format_bool_legacy(value)
    return str(value)


def format_date_iso(value: dt.date | None) -> str:
    return "" if value is None else value.isoformat()


def format_time_iso(value: dt.time | None) -> str:
    return "" if value is None else value.strftime("%H:%M:%S")
