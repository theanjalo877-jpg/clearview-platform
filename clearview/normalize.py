"""Turn a confirmed mapping + sheet into clean records and an explicit list of excluded rows.

Rules that matter for trust:
* An unknown value is never turned into 0. The row is excluded and the reason is kept.
* Every record keeps its sheet row number, so any KPI can show the rows behind it.
* Currency is per row. Conflicts between a cell's own currency and the row's currency exclude the row.
* Nothing here writes to the uploaded file.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal

from .ingest import Table
from .mapping import DATASETS, validate
from .values import parse_amount, parse_currency, parse_date, parse_number, parse_percent, text

IN_WORDS = {"in", "inflow", "receipt", "receive", "received", "credit", "cr", "deposit", "income", "money in", "+"}
OUT_WORDS = {"out", "outflow", "payment", "pay", "paid out", "debit", "dr", "withdrawal", "expense", "money out", "-"}
CENT = Decimal("0.01")


@dataclass
class Record:
    row: int
    currency: str
    values: dict
    assumptions: list[str] = field(default_factory=list)


@dataclass
class Excluded:
    row: int
    kind: str  # "problem" (data cannot be trusted) or "rule" (closed, cancelled, nothing outstanding)
    reasons: list[str]
    raw: dict


@dataclass
class Normalized:
    dataset: str
    file: str
    sheet: str
    header_row: int
    mapping: dict
    records: list[Record]
    excluded: list[Excluded]
    warnings: list[str]

    @property
    def problems(self) -> list[Excluded]:
        return [e for e in self.excluded if e.kind == "problem"]

    @property
    def total_rows(self) -> int:
        return len(self.records) + len(self.excluded)

    def date_range(self, key: str) -> tuple[date, date] | None:
        days = [r.values[key] for r in self.records if r.values.get(key)]
        return (min(days), max(days)) if days else None

    def source(self) -> str:
        return f"{self.file} › {self.sheet}"

    # ---- storage -------------------------------------------------------
    def to_json(self) -> dict:
        def enc(v):
            if isinstance(v, Decimal):
                return {"d": str(v)}
            if isinstance(v, date):
                return {"t": v.isoformat()}
            return v
        return {
            "dataset": self.dataset, "file": self.file, "sheet": self.sheet, "header_row": self.header_row,
            "mapping": self.mapping, "warnings": self.warnings,
            "records": [{"row": r.row, "currency": r.currency, "assumptions": r.assumptions,
                         "values": {k: enc(v) for k, v in r.values.items()}} for r in self.records],
            "excluded": [asdict(e) for e in self.excluded],
        }

    @classmethod
    def from_json(cls, data: dict) -> "Normalized":
        def dec(v):
            if isinstance(v, dict) and "d" in v:
                return Decimal(v["d"])
            if isinstance(v, dict) and "t" in v:
                return date.fromisoformat(v["t"])
            return v
        return cls(
            data["dataset"], data["file"], data["sheet"], data["header_row"], data["mapping"],
            [Record(r["row"], r["currency"], {k: dec(v) for k, v in r["values"].items()}, r.get("assumptions", []))
             for r in data["records"]],
            [Excluded(**e) for e in data["excluded"]], data.get("warnings", []),
        )


class MappingError(ValueError):
    pass


def _raw(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        out[k] = v.isoformat() if isinstance(v, date) else (v if isinstance(v, (int, float)) else str(v)[:80])
    return out


def normalize(table: Table, dataset: str, mapping: dict) -> Normalized:
    check = validate(dataset, mapping, table.columns)
    if not check.ok:
        raise MappingError("; ".join(check.errors))
    if dataset == "pnl":
        from .pnl import normalize_pnl
        return normalize_pnl(table, mapping)
    if dataset == "collections":
        from .collections_summary import normalize_collections
        return normalize_collections(table, mapping)
    fields = mapping["fields"]
    cur = mapping["currency"]
    order = mapping.get("date_order", "dmy")
    closed = {s.strip().lower() for s in mapping.get("closed_statuses", [])}
    spec = DATASETS[dataset]
    kinds = {f.key: f.kind for f in spec.fields}

    records: list[Record] = []
    excluded: list[Excluded] = []
    raw_rows: dict[int, dict] = {}

    from .sections import is_total_row
    for row_no, row in zip(table.row_numbers, table.rows):
        raw_rows[row_no] = row
        if is_total_row(row.values()):
            # A TOTAL / Grand Total line repeats the rows above it: counting it would double the figure.
            excluded.append(Excluded(row_no, "rule", ["total line — the rows above are counted, not this sum"], _raw(row)))
            continue
        problems: list[str] = []
        assumptions: list[str] = []
        vals: dict = {}
        cell_currencies: set[str] = set()
        bad: set[str] = set()  # fields whose cell could not be read

        def get(key):
            return row.get(fields[key]) if fields.get(key) else None

        # currency for the row
        if cur["mode"] == "column":
            currency, problem = parse_currency(row.get(cur["value"]))
            if problem:
                problems.append(f"currency {problem}")
        else:
            currency = cur["value"]

        for key, column in fields.items():
            value = row.get(column)
            kind = kinds[key]
            if kind == "amount":
                amount, cell_cur, problem = parse_amount(value)
                if cell_cur:
                    cell_currencies.add(cell_cur)
                vals[key] = amount
                if problem and problem != "blank":
                    problems.append(f"'{column}' is {problem}")
                    bad.add(key)
            elif kind == "number":
                vals[key], problem = parse_number(value)
                if problem and problem != "blank":
                    problems.append(f"'{column}' is {problem}")
                    bad.add(key)
            elif kind == "percent":
                vals[key], _ = parse_percent(value)  # informational only, never blocks a row
            elif kind == "date":
                vals[key], problem = parse_date(value, order)
                if problem and problem != "blank":
                    problems.append(f"'{column}' {problem}")
                    bad.add(key)
            else:
                vals[key] = text(value)

        if currency and any(c != currency for c in cell_currencies):
            problems.append(f"an amount is written in {', '.join(sorted(cell_currencies))} but the row currency is {currency}")

        status = (vals.get("status") or "").strip().lower()
        rule = None
        if status and status in closed:
            rule = f"status '{vals['status']}'"

        if dataset in ("receivables", "payables"):
            _ledger_row(vals, fields, mapping, problems, assumptions, bad)
        elif dataset == "cash_plan":
            _cash_row(vals, fields, problems, bad)
        else:
            _job_row(vals, fields, problems, bad)

        if not problems and not rule:
            if dataset in ("receivables", "payables") and vals["open_amount"] <= 0:
                rule = "nothing outstanding" if vals["open_amount"] == 0 else "credit balance (overpaid) — review separately"
            if dataset == "cash_plan" and vals["amount"] == 0:
                rule = "zero amount"

        if problems:
            excluded.append(Excluded(row_no, "problem", problems, _raw(row)))
        elif rule:
            excluded.append(Excluded(row_no, "rule", [rule], _raw(row)))
        else:
            records.append(Record(row_no, currency, vals, assumptions))

    warnings = list(check.warnings)
    # Duplicate references: never silently counted twice or silently dropped.
    if fields.get("reference"):
        seen: dict[str, list[Record]] = {}
        for r in records:
            ref = (r.values.get("reference") or "").strip().lower()
            if ref:
                seen.setdefault(ref, []).append(r)
        dupes = {id(r) for group in seen.values() if len(group) > 1 for r in group}
        if dupes:
            for r in [r for r in records if id(r) in dupes]:
                excluded.append(Excluded(r.row, "problem", [f"reference '{r.values['reference']}' appears on more than one row — review before counting"],
                                         _raw(raw_rows[r.row])))
            records = [r for r in records if id(r) not in dupes]
            warnings.append(f"{len(dupes)} rows share a reference with another row and were set aside for review.")
    currencies = sorted({r.currency for r in records})
    if len(currencies) > 1:
        warnings.append("More than one currency: " + ", ".join(currencies) + ". Amounts are never added across currencies or converted.")
    excluded.sort(key=lambda e: e.row)
    return Normalized(dataset, table.file, table.sheet, table.header_row, mapping, records, excluded, warnings)


def _ledger_row(vals, fields, mapping, problems, assumptions, bad):
    if not vals.get("party"):
        problems.append("no customer/supplier name")
    if vals.get("due_date") is None and not any("'" + fields["due_date"] + "'" in p for p in problems):
        problems.append("due date is blank")
    gross, paid, balance = vals.get("gross_amount"), vals.get("amount_paid"), vals.get("balance")
    if any(p.startswith("'") for p in problems if "is " in p and ("amount" in p or "not a number" in p or "placeholder" in p)):
        return  # an amount cell is unreadable; already explained
    if fields.get("balance"):
        if balance is None:
            problems.append(f"'{fields['balance']}' is blank")
            return
        if gross is not None and paid is not None and abs(gross - paid - balance) > CENT:
            problems.append(f"gross {gross} − paid {paid} ≠ balance {balance}")
            return
        vals["open_amount"] = balance
        return
    if gross is None:
        problems.append(f"'{fields['gross_amount']}' is blank")
        return
    if fields.get("amount_paid"):
        if paid is None:
            if mapping.get("blank_paid_is_zero"):
                paid = Decimal(0)
                assumptions.append("blank paid treated as 0 (your setting)")
            else:
                problems.append(f"'{fields['amount_paid']}' is blank (unknown, not zero)")
                return
        vals["open_amount"] = gross - paid
    else:
        vals["open_amount"] = gross


def _cash_row(vals, fields, problems, bad):
    if vals.get("date") is None and "date" not in bad:
        problems.append("date is blank")
    amount = vals.get("amount")
    if amount is None:
        if "amount" not in bad:
            problems.append(f"'{fields['amount']}' is blank")
        return
    if fields.get("direction"):
        word = (vals.get("direction") or "").strip().lower()
        if word in IN_WORDS:
            vals["amount"] = abs(amount)
        elif word in OUT_WORDS:
            vals["amount"] = -abs(amount)
        else:
            problems.append(f"direction '{vals.get('direction') or 'blank'}' is not in/out")


def _job_row(vals, fields, problems, bad):
    if vals.get("date") is None and "date" not in bad:
        problems.append("job date is blank")
    if bad & {"revenue", "unit_cost", "quantity", "total_cost", "discount"}:
        return
    revenue = vals.get("revenue")
    if revenue is None:
        problems.append(f"'{fields['revenue']}' is blank")
    elif revenue <= 0:
        problems.append("revenue is zero or negative, so margin is undefined")
    unit, qty, total = vals.get("unit_cost"), vals.get("quantity"), vals.get("total_cost")
    if fields.get("unit_cost"):
        if unit is None or qty is None:
            problems.append("unit cost or quantity is blank, so job cost is unknown")
            return
        cost = unit * qty
        if fields.get("total_cost") and total is not None:
            tolerance = max(abs(total) * Decimal("0.005"), CENT)
            if abs(cost - total) > tolerance:
                problems.append(f"unit cost {unit} × quantity {qty} = {cost}, but total cost says {total}")
                return
        vals["cost"] = cost
    else:
        if total is None:
            problems.append(f"'{fields['total_cost']}' is blank, so job cost is unknown")
            return
        vals["cost"] = total
    if revenue is not None and revenue > 0:
        vals["margin"] = revenue - vals["cost"]
        vals["margin_pct_computed"] = (vals["margin"] / revenue * 100).quantize(Decimal("0.1"))
