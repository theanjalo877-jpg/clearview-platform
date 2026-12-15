"""Profit & loss summaries (Sage, Zoho, QuickBooks, Tally "Income & Expense" reports).

A P&L export is not a list of transactions: it is headings ("Income", "Cost of Sales", "Overheads"), account lines,
and subtotal / profit lines. ClearView reads the account lines under each heading, adds them up itself, and uses the
sheet's own total and profit lines only to cross-check that sum — so a summary report can answer "is the business
profitable?" separately from "when does the cash arrive?".

Rules that matter for trust (same as every other sheet):
* A line it cannot place under income or cost is excluded and listed, never guessed.
* Unreadable amounts are excluded (unknown is not zero).
* Every record keeps its sheet row, so the profit figure can show the lines behind it.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .ingest import Table
from .values import parse_amount, parse_currency, text

INCOME = re.compile(r"\b(income|revenue|revenues|sales|turnover|fees? earned|other income)\b", re.I)
COST = re.compile(r"\b(cost of sales|cost of goods|cogs|direct costs?|cost of revenue|purchases)\b", re.I)
EXPENSE = re.compile(r"\b(expenses?|expenditures?|overheads?|operating costs?|administrative|admin|indirect|general)\b", re.I)
TOTAL = re.compile(r"\b(total|sub ?total|gross profit|gross loss|net profit|net loss|net income|operating profit|"
                   r"operating loss|profit before|profit after|ebitda|ebit|surplus|deficit)\b", re.I)
NET = re.compile(r"\b(net profit|net loss|net income|operating profit|operating loss|profit before tax|surplus|deficit)\b", re.I)
TOTAL_INCOME = re.compile(r"\btotal (income|revenue|sales|turnover)\b", re.I)

# Who pays: used to tell delayed insurance / credit income from cash taken at the till.
INSURANCE = re.compile(r"\b(insur\w*|claims?|tpa|daman|thiqa|nextcare|neuron|nas|axa|metlife|bupa|oman insurance|adnic|"
                       r"gig|mednet|almadallah|aafiya)\b", re.I)
CREDIT = re.compile(r"\b(credit|corporate|contract\w*|b2b|wholesale|government|projects?|retention|invoiced)\b", re.I)
CASH = re.compile(r"\b(cash|self[- ]?pay|walk[- ]?in|pos|card|counter|retail|pharmacy sales)\b", re.I)
PAYROLL = re.compile(r"\b(salar\w*|wages?|payroll|staff|gratuity|eosb|end of service|doctors?'? fees|commission)\b", re.I)
RENT = re.compile(r"\b(rent|lease|ejari)\b", re.I)


def channel(line: str) -> str:
    if INSURANCE.search(line):
        return "insurance"
    if CASH.search(line):
        return "cash"
    if CREDIT.search(line):
        return "credit"
    return "other"


def cost_kind(line: str) -> str:
    if PAYROLL.search(line):
        return "payroll"
    if RENT.search(line):
        return "rent"
    return "other"


def _heading(label: str) -> str | None:
    """income / cost / expense for a heading row, else None. Typos are tidied first ("GENERAL EXPENCES")."""
    from .sections import clean_header
    label = clean_header(label)
    if COST.search(label):
        return "cost"
    if INCOME.search(label) and not re.search(r"expens|expenditure|overhead|\bcosts?\b", label, re.I):
        return "income"     # "General income": "general" alone does not make it an expense heading
    if EXPENSE.search(label):
        return "expense"
    return None


def section_value(value) -> str | None:
    """From an explicit Type / Section column."""
    label = text(value).lower()
    if not label:
        return None
    if label in ("cr", "credit") or INCOME.search(label):
        return "income"
    if COST.search(label):
        return "cost"
    if label in ("dr", "debit") or EXPENSE.search(label) or "cost" in label:
        return "expense"
    return None


PERIOD = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\s*(?:to|-|–|until)\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", re.I)


def period_days(cells: list) -> int | None:
    """'For the period 01/09/2026 to 30/11/2026' in the title rows → 91 (day-first, as in the UAE)."""
    for cell in cells:
        m = PERIOD.search(text(cell))
        if not m:
            continue
        try:
            d1, m1, y1, d2, m2, y2 = (int(x) for x in m.groups())
            y1, y2 = (y + 2000 if y < 100 else y for y in (y1, y2))
            days = (date(y2, m2, d2) - date(y1, m1, d1)).days + 1
        except ValueError:
            continue
        if 1 <= days <= 400:
            return days
    from .layout import month_period
    found = month_period(cells)   # "P&L NOV 2026" → the whole month
    return found[1] if found else None


def normalize_pnl(table: Table, mapping: dict):
    from .normalize import Excluded, Normalized, Record, _raw
    fields = mapping["fields"]
    cur = mapping["currency"]
    records, excluded, stated = [], [], {}
    section = None
    run: list[Decimal] = []     # amounts of the lines since the last heading or total, to recognise unlabelled totals
    tol = Decimal("1")
    for row_no, row in zip(table.row_numbers, table.rows):
        label = text(row.get(fields["line"])).strip()
        if not label:
            # Sage puts the account name next to a nominal code; use any text cell on the row as the label.
            label = next((text(v).strip() for k, v in row.items()
                          if k != fields["amount"] and isinstance(v, str) and v.strip() and not v.strip().isdigit()), "")
        raw_amount = row.get(fields["amount"])
        amount, cell_cur, problem = parse_amount(raw_amount)
        if cur["mode"] == "column":
            currency, cproblem = parse_currency(row.get(cur["value"]))
        else:
            currency, cproblem = cur["value"], None
        explicit = section_value(row.get(fields["section"])) if fields.get("section") else None
        head = _heading(label) if label else None
        if not label and amount is not None and (run or stated):
            # A total line with no label (common in hand-made reports): it repeats the sum of the lines above
            # it, or a total already given. Used only to cross-check, never added again.
            if run and abs(sum(run) - amount) <= tol:
                key = {"income": "income", "cost": "cost_total", "expense": "expense_total"}.get(section, "total")
                stated.setdefault(key, (amount, row_no, f"unlabelled total under {section or 'the lines above'}"))
                excluded.append(Excluded(row_no, "rule", ["total line without a label — it equals the sum of the lines "
                                                          "above, so it is used only to cross-check"], _raw(row)))
                run = []
                continue
            if any(abs(v[0] - amount) <= tol for v in stated.values()):
                excluded.append(Excluded(row_no, "rule", ["repeats a total given above — not counted again"], _raw(row)))
                continue
        if TOTAL.search(label):
            if amount is not None:
                key = ("net" if NET.search(label) else "income" if TOTAL_INCOME.search(label)
                       else "gross" if re.search(r"gross (profit|loss)", label, re.I) else label.lower())
                stated.setdefault(key, (amount, row_no, label))
            excluded.append(Excluded(row_no, "rule", ["total / profit line — used only to cross-check ClearView's sum"], _raw(row)))
            run = []
            continue
        if amount is None and problem == "blank":
            if head:
                section = head
                run = []
                excluded.append(Excluded(row_no, "rule", [f"heading: lines below count as {head}"], _raw(row)))
            elif label:
                excluded.append(Excluded(row_no, "rule", ["no amount on this line"], _raw(row)))
            continue
        problems = []
        if amount is None:
            problems.append(f"'{fields['amount']}' is {problem}")
        if cproblem:
            problems.append(f"currency {cproblem}")
        if cell_cur and currency and cell_cur != currency:
            problems.append(f"the amount is written in {cell_cur} but the row currency is {currency}")
        where = explicit or section
        if not label:
            problems.append("no account name")
        if where is None:
            problems.append("not under an income or expense heading, so it cannot be classified")
        if problems:
            excluded.append(Excluded(row_no, "problem", problems, _raw(row)))
            continue
        values = {"line": label, "section": where, "amount": amount}
        values["kind"] = channel(label) if where == "income" else cost_kind(label)
        records.append(Record(row_no, currency, values, []))
        run.append(amount)

    warnings = []
    # Some exports show costs as negative numbers. If (nearly) all cost lines are negative, that is the
    # sheet's sign convention, not refunds: costs are then read as positive amounts, and this is stated.
    costs = [r for r in records if r.values["section"] != "income"]
    if costs and sum(1 for r in costs if r.values["amount"] < 0) >= 0.8 * len(costs):
        for r in costs:
            r.values["amount"] = -r.values["amount"]
            r.assumptions.append("cost shown as a negative number in the sheet; read as a cost")
        warnings.append("Costs are written as negative numbers in this report; ClearView reads them as costs.")
    totals = summary_of(records)
    income_stated = stated.get("income")
    if income_stated and abs(income_stated[0] - totals["income"]) > Decimal("1"):
        warnings.append(f"The sheet's '{income_stated[2]}' (row {income_stated[1]}) says {income_stated[0]:,.2f}; "
                        f"the income lines add up to {totals['income']:,.2f}. Check the lines before relying on it.")
    net_stated = stated.get("net")
    if net_stated and abs(abs(net_stated[0]) - abs(totals["net"])) > Decimal("1"):
        warnings.append(f"The sheet's '{net_stated[2]}' (row {net_stated[1]}) says {net_stated[0]:,.2f}; "
                        f"ClearView's sum of the lines gives {totals['net']:,.2f}.")
    mapping = {**mapping, "stated": {k: {"amount": str(v[0]), "row": v[1], "label": v[2]} for k, v in stated.items()
                                     if k in ("net", "income", "gross")}}
    excluded.sort(key=lambda e: e.row)
    return Normalized("pnl", table.file, table.sheet, table.header_row, mapping, records, excluded, warnings)


def summary_of(records, currency: str | None = None) -> dict:
    """Income, costs and profit from P&L records (one currency only; others are left out by the caller)."""
    rows = [r for r in records if currency is None or r.currency == currency]
    out = {"income": Decimal(0), "cost": Decimal(0), "expense": Decimal(0),
           "by_channel": {"insurance": Decimal(0), "credit": Decimal(0), "cash": Decimal(0), "other": Decimal(0)},
           "payroll": Decimal(0), "rent": Decimal(0)}
    for r in rows:
        v = r.values
        if v["section"] == "income":
            out["income"] += v["amount"]
            out["by_channel"][v.get("kind", "other")] += v["amount"]
        else:
            out[v["section"]] += v["amount"]
            if v.get("kind") in ("payroll", "rent"):
                out[v["kind"]] += v["amount"]
    out["gross"] = out["income"] - out["cost"]
    out["net"] = out["income"] - out["cost"] - out["expense"]
    return out
