"""Strict cell parsing. Unknown is never zero: every parser returns None plus a reason."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

CURRENCIES = ("AED", "USD", "EUR", "GBP", "SAR", "OMR", "QAR", "KWD", "BHD", "INR", "PKR", "CAD", "AUD")
SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "د.إ": "AED"}
_CUR = "|".join(CURRENCIES)
_PLACEHOLDERS = {"", "-", "--", "—", "n/a", "na", "nil", "none", "null", "tbc", "tba", "?", "unknown", "#n/a", "#value!", "#ref!", "#div/0!"}
EXCEL_EPOCH = datetime(1899, 12, 30)


def parse_amount(value) -> tuple[Decimal | None, str | None, str | None]:
    """Return (amount, currency found in the cell, problem)."""
    if value is None:
        return None, None, "blank"
    if isinstance(value, bool):
        return None, None, "not a number"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and value != value:  # NaN
            return None, None, "blank"
        amount = Decimal(str(value))
        return (amount, None, None) if amount.is_finite() and amount.copy_abs() < 10**14 else (None, None, "not a number")
    if isinstance(value, Decimal):
        return (value, None, None) if value.is_finite() and value.copy_abs() < 10**14 else (None, None, "not a number")
    if isinstance(value, (date, datetime)):
        return None, None, "a date, not an amount"
    text = str(value).strip()
    if text.lower() in _PLACEHOLDERS:
        return None, None, "blank" if not text else f"placeholder '{text}'"
    currency = None
    for symbol, code in SYMBOLS.items():
        if symbol in text:
            if currency or text.count(symbol) != 1:
                return None, None, "multiple currency symbols"
            currency, text = code, text.replace(symbol, "")
    match = re.match(rf"^\s*({_CUR})\s*(.*)$", text, re.I) or re.match(rf"^(.*?)\s*({_CUR})\s*$", text, re.I)
    if match:
        groups = match.groups()
        code, text = (groups[0], groups[1]) if groups[0].upper() in CURRENCIES else (groups[1], groups[0])
        if currency and currency != code.upper():
            return None, None, "two currencies in one cell"
        currency = code.upper()
    text = text.replace(" ", "").replace("\u00a0", "")
    if "_" in text or (text.startswith("(") and ("-" in text or "+" in text)):
        return None, currency, "ambiguous amount"
    problem = _separator_problem(text)
    if problem:
        return None, currency, f"{problem} ('{str(value).strip()[:24]}')"
    text = text.replace(",", "")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    if text.endswith("-") and text[:-1].replace(".", "").isdigit():
        negative, text = True, text[:-1]
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None, currency, f"not a number ('{str(value).strip()[:24]}')"
    if not amount.is_finite() or amount.copy_abs() >= 10**14:
        return None, currency, "not a number"
    return (-amount if negative else amount), currency, None


def _separator_problem(text: str) -> str | None:
    """Commas are read only as thousands separators (1,234.56 or Indian 1,23,456.00).

    '1.234,56' or '12,5' is a comma used as the decimal mark; dropping the comma would silently turn
    12,5 into 125, so such cells are reported instead of guessed.
    """
    body = text.strip("()").rstrip("-").lstrip("+-")
    if "," not in body:
        return None
    if "." in body and body.rfind(",") > body.rfind("."):
        return "a comma is used as the decimal mark"
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})", body.split(".")[0]):
        return "commas are not in thousands positions (decimal comma?)"
    return None


def parse_number(value) -> tuple[Decimal | None, str | None]:
    amount, currency, problem = parse_amount(value)
    if problem is None and currency:
        return None, "a money amount where a count was expected"
    return amount, problem


def parse_percent(value) -> tuple[Decimal | None, str | None]:
    if isinstance(value, str) and value.strip().endswith("%"):
        amount, problem = parse_number(value.strip()[:-1])
        return amount, problem
    amount, problem = parse_number(value)
    if amount is not None and amount.copy_abs() <= 1 and isinstance(value, float):
        amount = amount * 100  # Excel stores 22% as 0.22
    return amount, problem


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(value, order: str = "dmy", allow_serial: bool = True) -> tuple[date | None, str | None]:
    """Dates from Excel cells. Text dates follow the confirmed day/month order (UAE default: day first)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "blank"
    if isinstance(value, datetime):
        return value.date(), None
    if isinstance(value, date):
        return value, None
    if isinstance(value, bool):
        return None, "not a date"
    if isinstance(value, (int, float)):
        if allow_serial and 20000 <= value <= 80000:
            return (EXCEL_EPOCH + timedelta(days=float(value))).date(), None
        return None, "a number, not a date"
    text = str(value).strip()
    if text.lower() in _PLACEHOLDERS:
        return None, f"placeholder '{text}'"
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?$", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$", text)
        if m:
            a, b, y = map(int, m.groups())
            y = y + 2000 if y < 100 else y
            d, mo = (a, b) if order == "dmy" else (b, a)
        else:
            m = re.match(r"^(\d{1,2})[ \-]([A-Za-z]{3})[A-Za-z]*[ \-,]+(\d{4})$", text) or None
            m2 = re.match(r"^([A-Za-z]{3})[A-Za-z]*[ \-](\d{1,2}),?[ \-](\d{4})$", text)
            if m and m.group(2).lower() in _MONTHS:
                d, mo, y = int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3))
            elif m2 and m2.group(1).lower() in _MONTHS:
                mo, d, y = _MONTHS[m2.group(1).lower()], int(m2.group(2)), int(m2.group(3))
            else:
                return None, f"unrecognised date ('{text[:24]}')"
    try:
        return date(y, mo, d), None
    except ValueError:
        return None, f"impossible date ('{text[:24]}')"


def parse_currency(value) -> tuple[str | None, str | None]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "blank"
    text = str(value).strip().upper()
    text = SYMBOLS.get(str(value).strip(), text)
    if text in ("DHS", "DH", "DIRHAM", "DIRHAMS", "AED."):
        text = "AED"
    return (text, None) if text in CURRENCIES else (None, f"unrecognised currency ('{str(value).strip()[:12]}')")


def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def header_currency(header: str) -> str | None:
    m = re.search(rf"\b({_CUR})\b", header.upper())
    return m.group(1) if m else None
