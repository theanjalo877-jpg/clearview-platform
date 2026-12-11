from datetime import date
from decimal import Decimal

import pytest

from clearview.values import parse_amount, parse_currency, parse_date, parse_percent


@pytest.mark.parametrize("raw, amount, cur", [
    (1250, Decimal("1250"), None), ("1,250.50", Decimal("1250.50"), None), ("AED 1,250", Decimal("1250"), "AED"),
    ("1,250 AED", Decimal("1250"), "AED"), ("(300)", Decimal("-300"), None), ("$40", Decimal("40"), "USD"),
    ("300-", Decimal("-300"), None), (0, Decimal("0"), None),
])
def test_amounts(raw, amount, cur):
    got, c, problem = parse_amount(raw)
    assert problem is None and got == amount and c == cur


@pytest.mark.parametrize("raw", [None, "", "  ", float("nan"), "n/a", "TBC", "-", "#N/A", "?", "unknown"])
def test_unknown_is_never_zero(raw):
    got, _, problem = parse_amount(raw)
    assert got is None and problem is not None


def test_garbage_and_dates_are_not_amounts():
    assert parse_amount("twelve")[0] is None
    assert parse_amount(date(2026, 1, 1))[2] == "a date, not an amount"
    assert parse_amount("USD 5 EUR")[0] is None


def test_dates_day_first_and_month_first():
    assert parse_date("03/04/2026", "dmy")[0] == date(2026, 4, 3)
    assert parse_date("03/04/2026", "mdy")[0] == date(2026, 3, 4)
    assert parse_date("2026-12-31")[0] == date(2026, 12, 31)
    assert parse_date("5 Jan 2027")[0] == date(2027, 1, 5)
    assert parse_date(46000)[0] == date(2025, 12, 9)  # Excel serial
    assert parse_date("31/02/2026")[0] is None
    assert parse_date("TBC")[0] is None and parse_date(None)[1] == "blank"


def test_currency_and_percent():
    assert parse_currency("dhs")[0] == "AED"
    assert parse_currency("XYZ")[0] is None
    assert parse_percent("22%")[0] == Decimal("22")
    assert parse_percent(0.22)[0] == Decimal("22.00")
