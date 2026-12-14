"""Reducing-balance loan schedule (carried over from the original ClearView finance module)."""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from math import expm1, isfinite, log1p


def loan_schedule(principal: float, annual_pct: float, months: int, first_due: date):
    """Rows of (due date, instalment, capital, interest, balance after). Equal instalments, last one settles."""
    if (not isinstance(months, int) or not 1 <= months <= 1200
            or not isfinite(principal) or not isfinite(annual_pct)
            or principal <= 0 or annual_pct < 0 or not isfinite(principal * (annual_pct / 1200))):
        raise ValueError("Principal and term must be positive; the rate cannot be negative.")
    rate = annual_pct / 1200
    payment = principal / months if not rate else principal * rate / -expm1(-months * log1p(rate))
    balance = principal
    rows = []
    for offset in range(months):
        month_number = first_due.month - 1 + offset
        year, month = first_due.year + month_number // 12, month_number % 12 + 1
        due = date(year, month, min(first_due.day, monthrange(year, month)[1]))
        interest = round(balance * rate, 2)
        capital = balance if offset == months - 1 else min(balance, round(payment - interest, 2))
        balance = round(balance - capital, 2)
        rows.append((due, round(capital + interest, 2), capital, interest, balance))
    return rows
