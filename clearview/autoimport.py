"""One drop, every sheet: recognise what each sheet of a workbook is and map its columns automatically.

For a non-technical owner the manual mapper (choose a dataset, a sheet, a header row, then each column) is the
slow part. This module does the same steps by itself and shows the result for one confirmation:

1. every sheet is read (headers found the same way as the manual mapper);
2. each sheet is scored against every dataset — customer invoices, supplier bills, planned cash, job costing and
   P&L summaries — using the sheet name, the column names *and* what the cells actually contain
   (a "Due" column must hold dates, an amount column numbers);
3. the best mapping per sheet is validated with exactly the rules the manual mapper uses and normalised, so the
   rows it would use or exclude are known before anything is saved.

Nothing is saved here. `services.apply_import` stores what the person confirms, with the same audit trail as a
manual upload, and the "Advanced manual column mapper" stays available for anything this does not recognise.
"""
from __future__ import annotations

import re
from decimal import Decimal
from dataclasses import dataclass, field

from . import breakdown, ingest, layout
from .mapping import DATASETS, default_closed, validate
from .normalize import MappingError, Normalized, normalize
from .pnl import EXPENSE, INCOME, channel, period_days
from .sections import Section, clean_header, is_total_row, preview, split
from .values import header_currency, parse_amount, parse_date

# Sheet names → dataset (a strong hint, never enough on its own: the columns must fit too).
SHEET_HINTS = (
    ("receivables", re.compile(r"receivabl|debtor|\bar\b|a/r|invoices?|sales ledger|claims?|insurance|aged", re.I)),
    ("payables", re.compile(r"payabl|creditor|\bap\b|a/p|bills?|suppliers?|purchase ledger|vendors?", re.I)),
    ("jobs", re.compile(r"job|trip|costing|projects?|departments?|work ?orders?|services?", re.I)),
    ("cash_plan", re.compile(r"cash ?(plan|flow)|planned|payroll|commitments?|budget|bank", re.I)),
    ("pnl", re.compile(r"p ?& ?l|p and l|profit|loss|income ?(statement|& ?expense|and expense)|i ?& ?e|trading", re.I)),
)

# Extra column names seen in UAE clinic, contracting and retail exports (on top of the manual mapper's aliases).
EXTRA = {
    "party": ("patient", "payer", "insurer", "insurance company", "insurance", "tpa", "debtor", "creditor", "company",
              "account", "customer / payer", "payor"),
    "reference": ("claim", "claim no", "claim number", "claim id", "claim ref", "doc no", "document", "txn no",
                  "transaction no", "lpo", "po no", "job id", "project", "project no", "visit no", "encounter"),
    "due_date": ("expected settlement", "settlement date", "expected payment", "expected date", "due by", "payment date",
                 "expected settlement date", "remittance date"),
    "invoice_date": ("claim date", "submission date", "submitted", "service date", "visit date", "posting date"),
    "gross_amount": ("claim amount", "claimed", "billed", "billed amount", "net claim", "gross claim", "invoice value",
                     "amount aed", "value", "net amount", "total aed"),
    "amount_paid": ("settled", "remitted", "amount settled", "paid to date", "collected"),
    "balance": ("pending", "pending amount", "amount pending", "due amount", "receivable", "payable", "open balance"),
    "status": ("claim status", "settlement status"),
    "date": ("month", "period", "date paid"),
    "description": ("payee", "purpose", "commitment", "expense"),
    "direction": ("in / out", "dr / cr", "dr/cr", "receipt / payment", "money in / out"),
    "category": ("department", "speciality", "specialty", "division", "cost centre", "cost center", "branch"),
    "revenue": ("income", "billing", "billed", "fees", "turnover"),
    "total_cost": ("direct cost", "expenses", "costs", "cost aed"),
    "line": ("account name", "account", "particulars", "description", "ledger", "nominal name", "head", "line item"),
    "amount": ("period", "current period", "this period", "period aed", "amount aed", "actual", "total aed", "year to date",
               "ytd"),
}

PROFILE_ROWS = 60


def _norm(h: str) -> str:
    h = clean_header(h)   # spacing, stray punctuation and common typos ("Insurence Amt" → "insurance amount")
    h = re.sub(r"\((?:aed|usd|eur|gbp|sar|inr)\)|\b(?:aed|usd|eur|gbp|sar|inr)\b", " ", str(h).lower())
    return re.sub(r"[^a-z0-9%/]+", " ", h).strip()


def _profile(table: ingest.Table) -> dict[str, dict]:
    """What each column holds: share of dates, numbers and text among its non-blank cells."""
    out = {}
    rows = table.rows[:PROFILE_ROWS]
    for col in table.columns:
        values = [r.get(col) for r in rows if r.get(col) not in (None, "") and not (isinstance(r.get(col), str) and not r.get(col).strip())]
        n = len(values) or 1
        dates = sum(1 for v in values if parse_date(v, "dmy", allow_serial=False)[0] is not None
                    or parse_date(v, "mdy", allow_serial=False)[0] is not None)
        nums = sum(1 for v in values if parse_amount(v)[0] is not None and not isinstance(v, bool))
        texts = sum(1 for v in values if isinstance(v, str) and parse_amount(v)[0] is None)
        out[col] = {"n": len(values), "date": dates / n, "num": nums / n, "text": texts / n}
    return out


def _fits(kind: str, prof: dict) -> bool:
    if prof["n"] == 0:
        return False
    if kind == "date":
        return prof["date"] >= 0.6
    if kind in ("amount", "number", "percent"):
        return prof["num"] >= 0.6 and prof["date"] < 0.6
    if kind in ("text", "status", "currency"):
        return prof["text"] >= 0.5
    return True


def smart_suggest(dataset: str, table: ingest.Table, prof: dict) -> dict:
    """Map columns by name (exact first, then whole-word phrase) and only where the cells fit the field."""
    spec = DATASETS[dataset]
    normed = {h: _norm(h) for h in table.columns}
    fields: dict[str, str] = {}
    taken: set[str] = set()
    order = sorted(spec.fields, key=lambda f: f.key not in spec.required)
    for exact in (True, False):
        for f in order:
            if f.key in fields:
                continue
            names = tuple(f.aliases) + EXTRA.get(f.key, ())
            for alias in names:
                hit = None
                for h in table.columns:
                    if h in taken or not normed[h]:
                        continue
                    if f.key == "total_cost" and "unit" in normed[h].split():
                        continue   # a per-unit cost is never a job's total cost
                    if f.key == "unit_cost" and "unit" not in normed[h].split() and "per" not in normed[h].split():
                        continue
                    ok = normed[h] == alias if exact else re.search(rf"(^| ){re.escape(alias)}( |$)", normed[h])
                    if ok and _fits(f.kind, prof[h]):
                        hit = h
                        break
                if hit:
                    fields[f.key] = hit
                    taken.add(hit)
                    break
    currency = None
    if "currency" in fields:
        currency = {"mode": "column", "value": fields.pop("currency")}
    else:
        found = {header_currency(h) for h in table.columns if header_currency(h)}
        currency = {"mode": "fixed", "value": found.pop() if len(found) == 1 else "AED"}
    return {"fields": fields, "currency": currency, "date_order": date_order(table, fields, spec),
            "blank_paid_is_zero": False, "closed_statuses": default_closed(dataset)}


def date_order(table: ingest.Table, fields: dict, spec) -> str:
    """Day-first unless a text date can only be month-first (e.g. 12/31/2026). UAE exports are day-first."""
    day_first = month_first = 0
    for f in spec.fields:
        if f.kind != "date" or f.key not in fields:
            continue
        for r in table.rows[:500]:
            v = r.get(fields[f.key])
            if not isinstance(v, str):
                continue
            m = re.match(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}", v)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                day_first += a > 12
                month_first += b > 12
    return "mdy" if month_first and not day_first else "dmy"


def _pnl_mapping(table: ingest.Table, prof: dict) -> dict | None:
    """A P&L summary: one label column with income/expense words, and an amount column."""
    labels = [c for c in table.columns if prof[c]["text"] >= 0.5]
    best_label, best_hits = None, 0
    for c in labels:
        cells = [str(r.get(c) or "") for r in table.rows[:200]]
        hits = sum(1 for v in cells if INCOME.search(v) or EXPENSE.search(v) or re.search(r"\b(profit|loss|cost)\b", v, re.I))
        if hits > best_hits:
            best_label, best_hits = c, hits
    if best_label is None or best_hits < 2:
        return None
    numeric = [c for c in table.columns if c != best_label and prof[c]["num"] >= 0.5 and prof[c]["date"] < 0.5]
    if not numeric:
        return None
    pref = ("current period", "this period", "period", "amount", "actual", "total", "value")
    amount = next((c for p in pref for c in numeric if p in _norm(c) and "ytd" not in _norm(c) and "year" not in _norm(c)),
                  numeric[0])
    found = {header_currency(h) for h in table.columns if header_currency(h)}
    return {"fields": {"line": best_label, "amount": amount},
            "currency": {"mode": "fixed", "value": found.pop() if len(found) == 1 else "AED"},
            "date_order": "dmy", "blank_paid_is_zero": False, "closed_statuses": []}


@dataclass
class Found:
    sheet: str
    header_row: int
    rows: int
    dataset: str | None = None
    mapping: dict | None = None
    result: Normalized | None = None
    score: float = 0.0
    reason: str = ""
    notes: list[str] = field(default_factory=list)
    section: str | None = None          # the table's title when a sheet holds several stacked tables
    last_row: int | None = None
    plain: str = ""                     # plain-English preview of the table

    @property
    def where(self) -> str:
        return f"{self.sheet} › {self.section}" if self.section else self.sheet

    @property
    def ok(self) -> bool:
        return self.dataset is not None and self.result is not None and bool(self.result.records)


def _score(dataset: str, mapping: dict, sheet: str) -> float:
    spec = DATASETS[dataset]
    mapped = mapping["fields"]
    score = sum(3 if k in spec.required else 1 for k in mapped)
    for name, pattern in SHEET_HINTS:
        if pattern.search(sheet):
            score += 6 if name == dataset else 0
    return score


def _collections_ok(table: ingest.Table, mapping: dict) -> bool:
    """A payer-type breakdown: most lines name insurance / cash / credit payers."""
    col = mapping["fields"].get("channel")
    labels = [str(r.get(col) or "") for r in table.rows if not is_total_row(r.values())]
    labels = [v for v in labels if v.strip()]
    return bool(labels) and len(labels) <= 40 and sum(channel(v) != "other" for v in labels) >= 0.5 * len(labels)


def _classify(found: Found, table: ingest.Table, name_hint: str, title_cells: list) -> None:
    """Pick the dataset this table is, map it and normalise it (in place on `found`)."""
    prof = _profile(table)
    candidates = []
    for key in ("receivables", "payables", "cash_plan", "jobs"):
        mapping = smart_suggest(key, table, prof)
        if validate(key, mapping, table.columns).ok:
            candidates.append((_score(key, mapping, name_hint), key, mapping))
    coll = smart_suggest("collections", table, prof)
    if validate("collections", coll, table.columns).ok and _collections_ok(table, coll):
        bonus = 6 if re.search(r"cash|insur|collect|payer|breakdown|mix", name_hint, re.I) else 3
        candidates.append((sum(2 for k in coll["fields"]) + bonus, "collections", coll))
    pnl = _pnl_mapping(table, prof)
    if pnl is not None and validate("pnl", pnl, table.columns).ok:
        # A P&L has few columns; a strong sheet-name hint or an income/expense layout makes it win.
        bonus = 8 if re.search(SHEET_HINTS[-1][1], name_hint) else 4
        candidates.append((len(pnl["fields"]) * 3 + bonus, "pnl", pnl))
    for score, key, mapping in sorted(candidates, key=lambda c: -c[0]):
        if key == "pnl":
            days = period_days(title_cells)
            if days:
                mapping = {**mapping, "period_days": days}
        try:
            result = normalize(table, key, mapping)
        except MappingError:
            continue
        if not result.records:
            continue
        found.dataset, found.mapping, found.result, found.score = key, mapping, result, score
        return
    found.reason = "not recognised — use the Advanced manual column mapper"


def _reference(section: Section, table: ingest.Table) -> str:
    """For a table that is not used (e.g. a specialty summary without dates): what it holds, counted once."""
    prof = _profile(table)
    nums = [c for c in table.columns if prof[c]["num"] >= 0.6 and prof[c]["date"] < 0.6]
    lines = [r for r in table.rows if not is_total_row(r.values())]
    if not nums:
        return f"{len(lines)} lines; no amounts to read."
    col = next((c for c in nums if re.search(r"revenue|income|amount|billed|value", c, re.I)), nums[-1])
    total = sum((parse_amount(r.get(col))[0] or 0) for r in lines)
    return f"{len(lines)} lines; '{col}' adds up to {total:,.0f} (total lines not counted)."


def scan(data: bytes, filename: str) -> list[Found]:
    """Every table in the file with the dataset it looks like, its mapping and the normalised result (nothing saved).

    A sheet holding one table is read exactly as the manual mapper reads it. A sheet with several stacked tables
    (each with its own title and header) is split, and each table is recognised on its own.
    """
    out: list[Found] = []
    sheets = {info.name: info for info in ingest.list_sheets(data, filename)}
    for name, raw in ingest.read_all(data, filename):
        info = sheets.get(name)
        title_cells = [v for r in raw[:8] for v in r if isinstance(v, str)]
        split_parts = split(name, raw)
        parts = [p for s in split_parts for p in layout.unfold(s)]
        unfolded = len(parts) != len(split_parts) or any(p.side_by_side for p in parts)
        if len(parts) >= 2 or unfolded:
            for part in parts:
                table = part.table(filename)
                found = Found(name, part.header_row, len(table), section=part.label, last_row=part.last_row,
                              plain=preview(part))
                out.append(found)
                _classify(found, table, f"{name} {part.title or ''}", title_cells)
                if found.dataset is None and not _as_breakdown(found, table, part.title):
                    found.reason = "recognised as a table but not used: " + _reference(part, table) + (
                        " Profit and cash figures come from the other tables on this sheet, so nothing is counted twice.")
            continue
        found = Found(name, info.header_row if info else 1, info.rows if info else 0)
        out.append(found)
        if not found.rows:
            found.reason = "empty sheet"
            continue
        try:
            table = ingest.read_sheet(data, filename, name)
        except ingest.IngestError as exc:
            found.reason = str(exc)
            continue
        found.header_row = table.header_row
        if not table.rows:
            found.reason = "no rows under the header"
            continue
        found.last_row = table.row_numbers[-1]
        if parts:
            found.plain = preview(parts[0])
        _classify(found, table, name, title_cells)
        if found.dataset is None:
            title = next((clean_title for clean_title in (_title(raw, table.header_row),) if clean_title), None)
            _as_breakdown(found, table, title)
    _one_breakdown_each(out)
    # One table per dataset reaches the desk: keep the best, flag the others.
    best: dict[str, Found] = {}
    for f in out:
        if f.dataset == "breakdowns":
            continue        # every breakdown is kept (each once); they never compete with each other
        if f.dataset and (f.dataset not in best or f.score > best[f.dataset].score):
            best[f.dataset] = f
    for f in out:
        if f.dataset and f.dataset != "breakdowns" and best[f.dataset] is not f:
            f.reason = f"also looks like {DATASETS[f.dataset].label.split(' (')[0].lower()}; '{best[f.dataset].where}' is used"
            f.dataset, f.result = None, None
    return out


def _title(raw: list[tuple], header_row: int) -> str | None:
    """The single text line above a header (a report title such as 'Clinic Income Report NOV 2026')."""
    for r in reversed(raw[:max(0, header_row - 1)]):
        cells = [v for v in r if not ingest._blank(v)]
        if len(cells) == 1 and isinstance(cells[0], str) and re.search(r"[A-Za-z]", cells[0]):
            return " ".join(cells[0].split())
    return None


def _as_breakdown(found: Found, table: ingest.Table, title: str | None) -> bool:
    """A names-and-numbers table with no dates: kept as a breakdown, read in the file's own words."""
    result = breakdown.read(table, title)
    if result is None:
        return False
    found.dataset, found.result, found.mapping = "breakdowns", result, result.mapping
    found.reason = ""
    return True


def _one_breakdown_each(out: list[Found]) -> None:
    """The same lines twice (a sheet copied into another, a ranking of the same figures, the P&L's own income
    lines) are shown once; the fuller table is kept."""
    pnl = next((f for f in out if f.dataset == "pnl" and f.result), None)
    kept: list[Found] = []
    for f in out:
        if f.dataset != "breakdowns":
            continue
        meta, recs = breakdown.tables(f.result)[0]
        if pnl is not None and breakdown.repeats_pnl(meta, recs, pnl.result.records):
            f.dataset, f.result = None, None
            f.reason = f"same lines and amounts as the P&L in '{pnl.where}' — counted there, not shown twice"
            continue
        twin = next((k for k in kept if breakdown.repeats(meta, recs, *breakdown.tables(k.result)[0])), None)
        if twin is not None:
            f.dataset, f.result = None, None
            f.reason = f"repeats '{twin.where}' (same names and amounts) — shown once"
            continue
        for k in [k for k in kept if breakdown.repeats(*breakdown.tables(k.result)[0], meta, recs)]:
            kept.remove(k)
            k.dataset, k.result = None, None
            k.reason = f"part of '{f.where}' (same names and amounts) — shown once"
        kept.append(f)


def describe(f: Found) -> str:
    """One plain line per mapped sheet, for the confirmation screen."""
    if not f.ok:
        return f.reason
    if f.dataset == "breakdowns":
        meta = f.result.mapping["tables"][0]
        cols = [meta["item"]] + ([meta["group"]] if meta.get("group") else []) + meta.get("attrs", []) + \
            [m["name"] for m in meta["measures"]]
        line = "read as written — columns " + ", ".join(f"'{c}'" for c in cols)
        main = meta.get("main")
        if main and meta.get("sums", {}).get(main) is not None:
            check = next((c for c in meta.get("checks", []) if c["measure"] == main), None)
            line += f"; '{main}' adds up to {Decimal(str(meta['sums'][main])):,.0f}"
            if check is not None:
                line += " (matches the file's own total)" if check["ok"] else \
                    f" (the file's total line says {Decimal(str(check['stated'])):,.0f})"
        return line + ". Shown for information only — not added to profit or cash, so nothing is counted twice."
    m = f.mapping["fields"]
    cols = ", ".join(f"{DATASETS[f.dataset].field(k).label} ← '{v}'" for k, v in m.items())
    return cols
