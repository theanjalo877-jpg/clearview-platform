"""Collections summaries: "Cash vs Insurance" breakdowns (billed, collected, pending per payer type).

These reports have no invoice dates, so ClearView takes only what they state — how much was collected and how
much is still pending, per payer type — and labels those as confirmed file figures. *When* the pending money
arrives is never read from them (there is nothing to read); it comes only from the collection cycle the owner
selects, and is shown as an assumption.
"""
from __future__ import annotations

from decimal import Decimal

from .ingest import Table
from .pnl import channel
from .sections import is_total_row
from .values import parse_amount, parse_currency, text

AMOUNTS = ("billed", "collected", "pending")


def normalize_collections(table: Table, mapping: dict):
    from .normalize import Excluded, Normalized, Record, _raw
    fields = mapping["fields"]
    cur = mapping["currency"]
    records, excluded, warnings, stated = [], [], [], {}
    for row_no, row in zip(table.row_numbers, table.rows):
        label = text(row.get(fields["channel"])).strip()
        if is_total_row(row.values()):
            for k in AMOUNTS:
                if fields.get(k):
                    amount = parse_amount(row.get(fields[k]))[0]
                    if amount is not None:
                        stated.setdefault(k, (amount, row_no))
            excluded.append(Excluded(row_no, "rule", ["total line — used only to cross-check, never added again"], _raw(row)))
            continue
        if cur["mode"] == "column":
            currency, cproblem = parse_currency(row.get(cur["value"]))
        else:
            currency, cproblem = cur["value"], None
        values, problems = {"channel": label, "kind": channel(label) if label else "other"}, []
        for k in AMOUNTS:
            if not fields.get(k):
                continue
            amount, _, problem = parse_amount(row.get(fields[k]))
            if amount is None and problem != "blank":
                problems.append(f"'{fields[k]}' is {problem}")
            values[k] = amount
        if not label:
            if all(values.get(k) is None for k in AMOUNTS):
                continue
            problems.append("no payer type on this line")
        if cproblem:
            problems.append(f"currency {cproblem}")
        if all(values.get(k) is None for k in AMOUNTS):
            excluded.append(Excluded(row_no, "rule", ["no amounts on this line"], _raw(row)))
            continue
        if problems:
            excluded.append(Excluded(row_no, "problem", problems, _raw(row)))
            continue
        if fields.get("billed") and fields.get("collected") and fields.get("pending") and None not in (
                values.get("billed"), values.get("collected"), values.get("pending")):
            gap = values["billed"] - values["collected"] - values["pending"]
            if abs(gap) > Decimal("1"):
                warnings.append(f"Row {row_no} ({label}): billed {values['billed']:,.0f} ≠ collected "
                                f"{values['collected']:,.0f} + pending {values['pending']:,.0f}.")
        records.append(Record(row_no, currency, values, []))
    sums = summary_of(records)
    for k, (amount, row_no) in stated.items():
        if abs(amount - sums[k]) > Decimal("1"):
            warnings.append(f"The total line (row {row_no}) says {k} {amount:,.2f}; the lines above add up to "
                            f"{sums[k]:,.2f}. ClearView uses the lines.")
    mapping = {**mapping, "stated": {k: {"amount": str(v[0]), "row": v[1]} for k, v in stated.items()}}
    return Normalized("collections", table.file, table.sheet, table.header_row, mapping, records, excluded, warnings)


def summary_of(records, currency: str | None = None) -> dict:
    out = {k: Decimal(0) for k in AMOUNTS}
    out["by_channel"] = {}
    for r in records:
        if currency is not None and r.currency != currency:
            continue
        ch = out["by_channel"].setdefault(r.values.get("kind", "other"), {k: Decimal(0) for k in AMOUNTS})
        for k in AMOUNTS:
            if r.values.get(k) is not None:
                out[k] += r.values[k]
                ch[k] += r.values[k]
    return out
