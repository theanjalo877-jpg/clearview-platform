"""Breakdowns: the summary tables a business keeps (income by department and doctor, sales by branch, staff
productivity, a specialty summary). They have names and numbers but no dates or invoices.

They do not change profit or the cash forecast — the P&L and the dated sheets do that — but they answer the
questions an owner asks next: *where does the money come from, and who brings it in?* ClearView reads them as
they are written and shows them in the file's own words:

* only the file's own column headings are used; an unnamed column is never shown as data;
* a label written once above its rows (a department above its doctors) is carried down to those rows, and this
  is stated;
* "-" means nothing (0) in hand-made reports, and is read that way, also stated; anything unreadable is left out
  of that column's sum (unknown is not zero);
* total lines — "Total", "Grand Total", or a line with numbers but no name — are never added again: ClearView adds
  the lines itself and shows whether it agrees with the file's own total;
* an unnamed side column that holds each group's subtotal is checked against the group, not shown as data;
* averages, rates and percentages are shown per line and never summed; counts (days, services) are kept apart
  from money;
* a table that repeats another one (the same names with the same amounts) is shown once.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .ingest import Table, _blank
from .normalize import Excluded, Normalized, Record, _raw
from .sections import is_total_row
from .values import header_currency, parse_amount, text

RATIO = re.compile(r"\b(avg|average|mean|ratio|rate|per|%|percent|percentage|share|margin)\b|%|/\s*(day|month|visit|patient|hour)", re.I)
COUNT = re.compile(r"\b(no|nos|number|count|qty|quantity|days?|visits?|patients?|services?|sessions?|units?|hours?|"
                   r"cases?|procedures?|headcount|staff|employees|orders?|transactions?|items?|tickets?)\b", re.I)
MONEY = re.compile(r"\b(amount|income|revenue|sales|turnover|fees?|payments?|paid|insurance|claim\w*|billed|"
                   r"collected|cost|expenses?|price|value|aed|usd|profit|cash|credit|card)\b", re.I)   # not "total"
TOL = Decimal("1")
NAMED = re.compile(r"^Column \d+$")


def _key(v) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text(v).lower()).strip()


def _cents(v: Decimal) -> Decimal:
    """A sum of spreadsheet floats, to the cent (cell values such as 4166.666666667 leave long tails)."""
    return v.quantize(Decimal("0.01")) if v == v.to_integral_value() or abs(v) >= 1 else v


def _amount(v) -> tuple[Decimal | None, str | None]:
    """(value, note). '-' and other placeholders → 0 with a note; unreadable → None."""
    if _blank(v):
        return None, "blank"
    if isinstance(v, bool):
        return None, "unreadable"
    a, _, problem = parse_amount(v)
    if a is not None:
        return a, None
    if problem and problem.startswith("placeholder"):
        return Decimal(0), "dash"
    return None, "unreadable"


@dataclass
class Shape:
    labels: list[str]
    group: str | None
    item: str
    measures: list[dict]          # [{"name", "kind": money|count|ratio}]
    subtotal_cols: list[str]
    ignored: list[str]


def _shape(table: Table) -> Shape | None:
    body = [r for r in table.rows if not is_total_row(r.values())]
    n = len(body)
    if n < 2:
        return None
    labels, measures, unnamed_nums, ignored = [], [], [], []
    for c in table.columns:
        cells = [r.get(c) for r in body if not _blank(r.get(c))]
        if not cells:
            continue
        nums = sum(_amount(v)[0] is not None for v in cells)
        words = sum(1 for v in cells if isinstance(v, str) and _amount(v)[0] is None and re.search(r"[A-Za-z]", v))
        unnamed = bool(NAMED.match(c))
        if words >= 0.6 * len(cells) and words >= 1:
            if unnamed:
                ignored.append(c)
            else:
                labels.append(c)
        elif nums >= 0.8 * len(cells) and any(_amount(v)[1] is None for v in cells):
            if unnamed:
                unnamed_nums.append(c)
            else:
                kind = "ratio" if RATIO.search(c) else "count" if COUNT.search(c) and not MONEY.search(c) else "money"
                measures.append({"name": c, "kind": kind})
        else:
            ignored.append(c)
    if not labels or not measures:
        return None
    # Total lines and rows with no name at all say nothing about which column is filled down.
    body = [r for r in body if any(not _blank(r.get(c)) for c in labels) and not is_total_row(list(r.values()))] or body
    n = len(body)
    filled = {c: sum(not _blank(r.get(c)) for r in body) for c in labels}
    # A group column: filled on some rows only, with blanks below each filled cell, followed by another label column.
    group = next((c for c in labels[:-1] if filled[c] < 0.85 * n and not _blank(body[0].get(c))), None)
    rest = [c for c in labels if c != group]
    item = max(rest, key=lambda c: (len({_key(r.get(c)) for r in body if not _blank(r.get(c))}), -rest.index(c))) if rest else group
    if item is None:
        return None
    if group is None and len(rest) > 1:
        # A repeated label beside the item (e.g. Speciality next to each clinician) groups the lines.
        others = [c for c in rest if c != item]
        reps = [c for c in others if len({_key(r.get(c)) for r in body}) <= 0.6 * n]
        group = reps[0] if reps else None
    return Shape(labels, group, item, measures, unnamed_nums, ignored)


def _main(measures: list[dict], sums: dict) -> str | None:
    money = [m["name"] for m in measures if m["kind"] == "money"]
    if not money:
        return None
    named_total = [m for m in money if re.search(r"\btotal\b|claimed amount|grand", m, re.I)]
    pool = named_total or money
    return max(pool, key=lambda m: (abs(sums.get(m) or 0), -money.index(m)))


def read(table: Table, title: str | None = None, currency: str | None = None) -> Normalized | None:
    """The table as a breakdown, or None when it is not a names-and-numbers table."""
    shape = _shape(table)
    if shape is None:
        return None
    found_cur = {header_currency(h) for h in table.columns if header_currency(h)}
    cur = currency or (found_cur.pop() if len(found_cur) == 1 else "AED")
    records, excluded, notes = [], [], []
    stated: dict[str, tuple[Decimal, int]] = {}
    sums = {m["name"]: Decimal(0) for m in shape.measures if m["kind"] != "ratio"}   # an average is never added up
    dashes = unreadable = carried = 0
    group_now, group_row = None, None
    groups: list[dict] = []         # {"name", "row", "rows": [...]} to check side subtotal columns
    for row_no, row in zip(table.row_numbers, table.rows):
        values = list(row.values())
        label = text(row.get(shape.item)).strip()
        nums = [m for m in shape.measures if _amount(row.get(m["name"]))[0] is not None]
        if is_total_row(values) or (not label and not any(text(row.get(c)).strip() for c in shape.labels) and nums):
            for m in shape.measures:
                a = _amount(row.get(m["name"]))[0]
                if a is not None and m["name"] not in stated:
                    stated[m["name"]] = (a, row_no)
            excluded.append(Excluded(row_no, "rule", ["total line — ClearView adds the lines itself and uses this only "
                                                      "to cross-check"], _raw(row)))
            continue
        if shape.group and shape.group != shape.item:
            g = text(row.get(shape.group)).strip()
            if g:
                group_now, group_row = g, row_no
                groups.append({"name": g, "row": row_no, "first": row, "rows": []})
            elif group_now is not None:
                carried += 1
        if not label:
            if not nums:
                excluded.append(Excluded(row_no, "rule", ["no name and no amounts"], _raw(row)))
                continue
            label = group_now or ""
        if not label:
            excluded.append(Excluded(row_no, "problem", [f"no name in '{shape.item}'"], _raw(row)))
            continue
        vals = {"label": label}
        if shape.group and shape.group != shape.item:
            vals["group"] = text(row.get(shape.group)).strip() or group_now or ""
        for c in shape.labels:
            if c not in (shape.item, shape.group):
                vals["a:" + c] = text(row.get(c)).strip()
        assumptions = []
        for m in shape.measures:
            a, note = _amount(row.get(m["name"]))
            if note == "dash":
                dashes += 1
            elif note == "unreadable":
                unreadable += 1
                assumptions.append(f"'{m['name']}' could not be read and is left out of its total")
            vals["m:" + m["name"]] = a
            if a is not None and m["kind"] != "ratio":
                sums[m["name"]] += a
        if groups and shape.group and shape.group != shape.item:
            groups[-1]["rows"].append(vals)
        if shape.group and not text(row.get(shape.group)).strip() and group_now:
            assumptions.append(f"'{shape.group}' carried down from row {group_row}")
        records.append(Record(row_no, cur, vals, assumptions))
    if len(records) < 2:
        return None

    main = _main(shape.measures, sums)
    checks = []
    for m in shape.measures:
        if m["kind"] != "money" or m["name"] not in stated:
            continue
        said, row_no = stated[m["name"]]
        ok = abs(said - sums[m["name"]]) <= TOL
        checks.append({"measure": m["name"], "stated": str(said), "row": row_no, "sum": str(_cents(sums[m["name"]])), "ok": ok})
    # Unnamed side columns that hold each group's subtotal: checked, never shown.
    subtotals = []
    for c in shape.subtotal_cols:
        target, results = None, []
        for g in groups:
            v = _amount(g["first"].get(c))[0]
            if v is None:
                continue
            for m in [x["name"] for x in shape.measures if x["kind"] == "money"]:
                if abs(sum((r.get("m:" + m) or 0) for r in g["rows"]) - v) <= TOL:
                    target = target or m
                    results.append(m == target)
                    break
            else:
                results.append(False)
        if results and all(results):
            subtotals.append({"column": c, "measure": target, "groups": len(results), "ok": True})
            notes.append(f"An unnamed column holds each {shape.group or 'group'}'s subtotal of '{target}'; "
                         f"all {len(results)} agree with the lines, so it is not counted again.")
        else:
            notes.append(f"An unnamed column ({c}) is not shown: it has no heading.")
    for c in shape.ignored:
        notes.append(f"'{c}' is not shown: it is neither names nor amounts.")
    if carried:
        notes.append(f"'{shape.group}' is written once above its rows; ClearView carries it down to the "
                     f"{carried} row{'s' if carried != 1 else ''} below.")
    if dashes:
        notes.append("'-' is read as nothing (0), as hand-made reports use it.")
    if unreadable:
        notes.append(f"{unreadable} cell{'s' if unreadable != 1 else ''} could not be read; "
                     "each is left out of its column's total (unknown is not counted as zero).")
    warnings = [f"The file's total for '{c['measure']}' (row {c['row']}) says {Decimal(c['stated']):,.2f}; "
                f"the lines add up to {Decimal(c['sum']):,.2f}." for c in checks if not c["ok"]]
    meta = {"title": title or table.sheet, "item": shape.item, "group": shape.group if shape.group != shape.item else None,
            "attrs": [c for c in shape.labels if c not in (shape.item, shape.group)], "measures": shape.measures,
            "main": main, "sums": {k: str(_cents(v)) for k, v in sums.items()}, "checks": checks, "subtotals": subtotals,
            "notes": notes, "file": table.file, "sheet": table.sheet, "header_row": table.header_row}
    return Normalized("breakdowns", table.file, table.sheet, table.header_row, {"tables": [meta]}, records, excluded,
                      warnings)


# ---- the same lines twice ------------------------------------------------------

def _index(meta: dict, records) -> dict[str, set]:
    """name → every money amount on its line (rounded to the fils)."""
    out: dict[str, set] = {}
    money = [m["name"] for m in meta["measures"] if m["kind"] == "money"]
    for r in records:
        amounts = {Decimal(str(r.values.get("m:" + m))).quantize(Decimal("0.01")) for m in money
                   if r.values.get("m:" + m) is not None}
        out.setdefault(_key(r.values["label"]), set()).update(amounts)
    return out


def repeats(meta: dict, records, other_meta: dict, other_records) -> bool:
    """True when every line of this table appears in the other one with the same main amount, and the table has
    no column the other lacks (a sheet that adds visit counts or averages is never dropped as a repeat)."""
    main = meta.get("main")
    if not main or not records:
        return False
    theirs = {_key(m["name"]) for m in other_meta.get("measures", [])}
    if any(_key(m["name"]) not in theirs for m in meta.get("measures", []) if m["name"] != main):
        return False
    idx = _index(other_meta, other_records)
    for r in records:
        amount = r.values.get("m:" + main)
        if amount is None:
            continue
        if Decimal(str(amount)).quantize(Decimal("0.01")) not in idx.get(_key(r.values["label"]), set()):
            return False
    return True


def repeats_pnl(meta: dict, records, pnl_records) -> bool:
    """True when the table lists exactly the P&L's income (or expense) lines with the same amounts."""
    main = meta.get("main")
    if not main or not pnl_records:
        return False
    idx: dict[str, set] = {}
    for r in pnl_records:
        idx.setdefault(_key(r.values["line"]), set()).add(Decimal(str(r.values["amount"])).quantize(Decimal("0.01")))
    hits = 0
    for r in records:
        amount = r.values.get("m:" + main)
        if amount is None:
            continue
        if Decimal(str(amount)).quantize(Decimal("0.01")) not in idx.get(_key(r.values["label"]), set()):
            return False
        hits += 1
    return hits >= 2


# ---- one stored dataset holding every breakdown --------------------------------

def tables(n: Normalized | None) -> list[tuple[dict, list[Record]]]:
    """(meta, records) per table in a stored breakdowns dataset."""
    if n is None:
        return []
    metas = (n.mapping or {}).get("tables", [])
    by = {i: [] for i in range(len(metas))}
    for r in n.records:
        by.setdefault(int(r.values.get("t", 0)), []).append(r)
    return [(m, by.get(i, [])) for i, m in enumerate(metas)]


def combine(parts: list[Normalized], keep: Normalized | None = None) -> tuple[Normalized | None, list[str]]:
    """Merge breakdown tables (already stored ones first) into one dataset, each table once.

    Returns the merged dataset and a note per table left out because it repeats another; the dataset is None
    when the new files add no table that is not already stored.
    """
    entries: list[tuple[dict, list[Record], list[Excluded], list[str]]] = []
    new_keys = {(p.file, p.sheet, p.header_row) for p in parts}
    for meta, recs in tables(keep):
        if (meta.get("file"), meta.get("sheet"), meta.get("header_row")) in new_keys:
            continue            # the same sheet uploaded again: the new reading replaces the old one
        entries.append((meta, recs, [], []))
    for p in parts:
        for meta, recs in tables(p):
            entries.append((meta, recs, p.excluded, p.warnings))
    kept, skipped = [], []
    for meta, recs, exc, warn in entries:
        twin = next((k for k in kept if repeats(meta, recs, k[0], k[1])), None)
        if twin is not None:
            skipped.append(f"'{meta['title']}' ({meta['sheet']}) repeats '{twin[0]['title']}' ({twin[0]['sheet']}); shown once.")
            continue
        # A bigger table that contains an earlier, smaller one replaces it.
        smaller = [k for k in kept if repeats(k[0], k[1], meta, recs)]
        for k in smaller:
            kept.remove(k)
            skipped.append(f"'{k[0]['title']}' ({k[0]['sheet']}) is part of '{meta['title']}' ({meta['sheet']}); shown once.")
        kept.append((meta, recs, exc, warn))
    fresh = {id(meta) for p in parts for meta, _ in tables(p)}
    if not kept or not any(id(k[0]) in fresh for k in kept):
        return None, skipped        # nothing new: every table in the file is already stored
    metas, records, excluded, warnings = [], [], [], []
    for i, (meta, recs, exc, warn) in enumerate(kept):
        metas.append(meta)
        for r in recs:
            records.append(Record(r.row, r.currency, {**r.values, "t": i}, list(r.assumptions)))
        excluded.extend(exc)
        warnings.extend(warn)
    first = parts[0] if parts else keep
    return Normalized("breakdowns", first.file, ", ".join(dict.fromkeys(m["sheet"] for m in metas))[:120],
                      first.header_row, {"tables": metas}, records, excluded, warnings), skipped


INSURANCE_COL = re.compile(r"\binsur\w*|\bclaims?\b|\btpa\b", re.I)


def income_mix(n: Normalized | None, income: Decimal, currency: str) -> dict | None:
    """When a breakdown splits the same income by who pays (an 'Insurance' column beside the total), the share
    billed to insurers — only if that table's total equals the P&L income, so the two describe the same money."""
    for meta, recs in tables(n):
        recs = [r for r in recs if r.currency == currency]
        main = meta.get("main")
        if not main or not recs:
            continue
        total = sum((Decimal(str(r.values.get("m:" + main) or 0)) for r in recs), Decimal(0))
        if abs(total - income) > TOL:
            continue
        for m in meta["measures"]:
            if m["kind"] != "money" or m["name"] == main or not INSURANCE_COL.search(m["name"]):
                continue
            ins = sum((Decimal(str(r.values.get("m:" + m["name"]) or 0)) for r in recs), Decimal(0))
            if 0 < ins <= total + TOL:
                return {"insurance": ins, "column": m["name"], "total_column": main, "table": meta["title"],
                        "source": f"{meta['file']} › {meta['sheet']}"}
    return None
