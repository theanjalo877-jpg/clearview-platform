"""Schema mapper: which column means what. Nothing is computed until a person confirms a mapping.

A mapping is plain JSON so it can be stored with the upload batch and replayed:

    {"fields": {"due_date": "Due Date", ...},
     "currency": {"mode": "column" | "fixed", "value": "Currency" | "AED"},
     "date_order": "dmy" | "mdy",
     "blank_paid_is_zero": false,
     "closed_statuses": ["paid", "settled", ...]}
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .values import CURRENCIES, header_currency


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str  # text | amount | number | date | currency | status | percent
    help: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Dataset:
    key: str
    label: str
    purpose: str
    fields: tuple[Field, ...]
    required: tuple[str, ...]
    one_of: tuple[tuple[str, ...], ...] = ()  # at least one field from each group

    def field(self, key: str) -> Field:
        return next(f for f in self.fields if f.key == key)


_PARTY = ("customer", "customer name", "client", "client name", "supplier", "supplier name", "vendor", "party", "payee", "account name")
_REF = ("invoice", "invoice no", "invoice number", "inv no", "bill no", "bill number", "reference", "ref", "voucher no", "document no", "job card", "job no", "job card no")
_STATUS = ("status", "payment status", "state")
_CURRENCY = ("currency", "ccy", "cur")


def _ledger(kind: str, party_label: str) -> Dataset:
    return Dataset(
        key=kind,
        label="Customer invoices (money owed to you)" if kind == "receivables" else "Supplier bills (money you owe)",
        purpose="Overdue and upcoming " + ("receipts" if kind == "receivables" else "payments"),
        fields=(
            Field("party", party_label, "text", "Who the invoice is with.", _PARTY),
            Field("reference", "Invoice / bill reference", "text", "Used to trace and de-duplicate rows.", _REF),
            Field("invoice_date", "Invoice date", "date", "Optional. Shown in the evidence only.", ("invoice date", "date", "bill date", "doc date", "issue date")),
            Field("due_date", "Due date", "date", "Required. Rows without one are excluded from the weekly view.", ("due date", "due", "payment due", "due on", "payment due date")),
            Field("gross_amount", "Invoice amount (gross)", "amount", "Total of the invoice.", ("amount", "gross", "gross amount", "invoice amount", "invoice total", "total", "bill amount", "total amount")),
            Field("amount_paid", "Amount already paid", "amount", "Optional. Part payments reduce what is outstanding.", ("paid", "amount paid", "received", "amount received", "payments")),
            Field("balance", "Outstanding balance", "amount", "If mapped, used as the open amount directly.", ("balance", "balance due", "outstanding", "open amount", "amount due", "outstanding balance")),
            Field("currency", "Currency column", "currency", "Or choose one fixed currency below.", _CURRENCY),
            Field("status", "Status", "status", "Closed statuses (paid, cancelled…) are left out.", _STATUS),
        ),
        required=("party", "due_date"),
        one_of=(("gross_amount", "balance"),),
    )


DATASETS: dict[str, Dataset] = {
    "receivables": _ledger("receivables", "Customer"),
    "payables": _ledger("payables", "Supplier"),
    "cash_plan": Dataset(
        key="cash_plan",
        label="Planned cash movements (salaries, rent, loans, expected deposits)",
        purpose="Other money in and out in the next 30 days",
        fields=(
            Field("date", "Expected date", "date", "Required.", ("date", "expected date", "payment date", "value date")),
            Field("description", "Description", "text", "What the movement is.", ("description", "item", "details", "narration", "category")),
            Field("amount", "Amount", "amount", "Required. Use direction or signed amounts.", ("amount", "value", "total")),
            Field("direction", "Direction (in / out)", "text", "If not mapped, negative amounts are money out.", ("direction", "type", "in/out", "flow", "cash flow")),
            Field("currency", "Currency column", "currency", "Or choose one fixed currency below.", _CURRENCY),
            Field("status", "Status", "status", "Cancelled rows are left out.", _STATUS),
        ),
        required=("date", "amount"),
    ),
    "jobs": Dataset(
        key="jobs",
        label="Job cards / trips (revenue and cost per job)",
        purpose="Margin and discount checks per job",
        fields=(
            Field("date", "Job date", "date", "Required for the period shown.", ("date", "job date", "trip date", "completed", "service date")),
            Field("reference", "Job / trip reference", "text", "Used for the evidence trail.", _REF + ("trip", "trip id", "job")),
            Field("category", "Category", "text", "Service line, route or vehicle.", ("category", "service", "route", "vehicle", "type", "job type", "department")),
            Field("quantity", "Quantity", "number", "Needed whenever a per-unit cost is mapped.", ("qty", "quantity", "units", "hours", "parts qty", "trips")),
            Field("unit_cost", "Cost per unit", "amount", "Multiplied by quantity. Never used as a total.", ("unit cost", "cost per unit", "unit price cost", "rate cost", "cost/unit")),
            Field("total_cost", "Total cost", "amount", "If both are mapped, rows where unit cost × quantity disagrees are excluded.", ("total cost", "cost", "job cost", "operating cost", "cost amount", "operating cost aed")),
            Field("revenue", "Revenue (net of discount)", "amount", "What the customer is billed.", ("revenue", "sales", "invoice amount", "amount billed", "fare", "net sales", "sales aed")),
            Field("discount", "Discount given", "amount", "Optional. Compared with the discount threshold.", ("discount", "discount amount", "rebate")),
            Field("margin_pct", "Margin % (as typed in the sheet)", "percent", "Shown for comparison only. ClearView recomputes margin from revenue and cost.", ("margin", "margin %", "gp%", "gross margin %")),
            Field("currency", "Currency column", "currency", "Or choose one fixed currency below.", _CURRENCY),
            Field("status", "Status", "status", "Cancelled jobs are left out.", _STATUS),
        ),
        required=("date", "revenue"),
        one_of=(("unit_cost", "total_cost"),),
    ),
    "pnl": Dataset(
        key="pnl",
        label="Profit & loss summary (income and expenses)",
        purpose="Whether the business is profitable, separately from when cash arrives",
        fields=(
            Field("line", "Account / line name", "text", "Income and expense lines; headings and totals are recognised.",
                  ("account", "account name", "description", "particulars", "line", "item", "nominal", "name", "details")),
            Field("amount", "Amount for the period", "amount", "One amount per line.",
                  ("amount", "period", "current period", "this period", "total", "value", "balance", "actual")),
            Field("section", "Income / expense column", "text", "Optional. Otherwise read from the sheet's headings.",
                  ("type", "section", "category", "class", "group", "income/expense")),
            Field("currency", "Currency column", "currency", "Or choose one fixed currency below.", _CURRENCY),
        ),
        required=("line", "amount"),
    ),
    "collections": Dataset(
        key="collections",
        label="Collections summary (cash vs insurance / credit: billed, collected, pending)",
        purpose="How much was collected and how much is still awaited, by who pays — as stated in the report",
        fields=(
            Field("channel", "Payer / payment type", "text", "Insurance, cash, credit, corporate… Total lines are skipped.",
                  ("payer type", "payer", "payment type", "payment mode", "channel", "type", "source", "category", "mode")),
            Field("billed", "Billed / earned", "amount", "Optional. What was invoiced or claimed in the period.",
                  ("billed", "billed amount", "claimed", "gross", "revenue", "invoiced", "earned", "total billed")),
            Field("collected", "Collected", "amount", "Money already received.",
                  ("collected", "received", "settled", "paid", "cash collected", "amount collected", "remitted")),
            Field("pending", "Pending / outstanding", "amount", "Earned but not yet received.",
                  ("pending", "outstanding", "awaiting", "due", "balance", "receivable", "unpaid", "amount pending")),
            Field("currency", "Currency column", "currency", "Or choose one fixed currency below.", _CURRENCY),
        ),
        required=("channel",),
        one_of=(("collected", "pending"),),
    ),
}

DEFAULT_CLOSED = ["paid", "fully paid", "settled", "received", "closed", "cancelled", "canceled", "void", "refunded", "written off"]
CANCELLED_ONLY = ["cancelled", "canceled", "void", "deleted"]


def default_closed(dataset: str) -> list[str]:
    """Statuses that mean 'leave this row out'. For jobs and cash plans, 'Closed' means done, not excluded."""
    return list(DEFAULT_CLOSED if dataset in ("receivables", "payables") else CANCELLED_ONLY)


def _norm(text: str) -> str:
    text = re.sub(r"\((?:aed|usd|eur|gbp|sar)\)|\b(?:aed|usd|eur|gbp|sar)\b", " ", str(text).lower())
    return re.sub(r"[^a-z0-9%/]+", " ", text).strip()


def suggest(dataset: str, headers: list[str]) -> dict:
    """A first guess for a person to check. Exact alias matches only, so 'Unit Cost' never lands in Total cost."""
    spec = DATASETS[dataset]
    fields: dict[str, str] = {}
    taken: set[str] = set()
    normed = {h: _norm(h) for h in headers}
    for f in spec.fields:
        for alias in f.aliases:
            hit = next((h for h in headers if h not in taken and normed[h] == alias), None)
            if hit:
                fields[f.key], _ = hit, taken.add(hit)
                break
    currency = {"mode": "column", "value": fields.pop("currency")} if "currency" in fields else None
    if currency is None:
        found = {header_currency(h) for h in headers if header_currency(h)}
        currency = {"mode": "fixed", "value": found.pop() if len(found) == 1 else "AED"}
    return {"fields": fields, "currency": currency, "date_order": "dmy", "blank_paid_is_zero": False,
            "closed_statuses": default_closed(dataset)}


@dataclass
class Check:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # formulas and assumptions that will be applied

    @property
    def ok(self) -> bool:
        return not self.errors


def validate(dataset: str, mapping: dict, headers: list[str]) -> Check:
    spec = DATASETS[dataset]
    fields = mapping.get("fields", {})
    check = Check()
    for key, column in fields.items():
        if key not in {f.key for f in spec.fields}:
            check.errors.append(f"Unknown field '{key}'.")
        elif column not in headers:
            check.errors.append(f"Column '{column}' is not in the selected sheet.")
    used = [c for c in fields.values()]
    for column in {c for c in used if used.count(c) > 1}:
        check.errors.append(f"Column '{column}' is mapped to more than one field.")
    for key in spec.required:
        if not fields.get(key):
            check.errors.append(f"Map a column to '{spec.field(key).label}'.")
    for group in spec.one_of:
        if not any(fields.get(k) for k in group):
            check.errors.append("Map at least one of: " + ", ".join(f"'{spec.field(k).label}'" for k in group) + ".")

    currency = mapping.get("currency") or {}
    if currency.get("mode") == "column":
        if currency.get("value") not in headers:
            check.errors.append("Choose the currency column, or set one fixed currency.")
        elif currency.get("value") in used:
            check.errors.append("The currency column is also mapped to another field.")
        else:
            check.notes.append(f"Currency is read per row from '{currency['value']}'. Rows not in AED are listed separately and not converted.")
    elif currency.get("mode") == "fixed" and currency.get("value") in CURRENCIES:
        check.notes.append(f"Every row is treated as {currency['value']} (confirmed by you, not detected).")
        for key in ("gross_amount", "balance", "amount", "revenue", "unit_cost", "total_cost"):
            hinted = header_currency(fields.get(key, "") or "")
            if hinted and hinted != currency["value"]:
                check.errors.append(f"Column '{fields[key]}' says {hinted} but the fixed currency is {currency['value']}.")
    else:
        check.errors.append("Currency is required: choose a currency column or one fixed currency.")

    if mapping.get("date_order") not in ("dmy", "mdy"):
        check.errors.append("Choose whether text dates are day-first or month-first.")

    if dataset in ("receivables", "payables"):
        if fields.get("balance"):
            check.notes.append(f"Open amount = '{fields['balance']}'.")
            if fields.get("gross_amount") and fields.get("amount_paid"):
                check.notes.append("Rows where gross − paid ≠ balance are excluded for review.")
        elif fields.get("amount_paid"):
            check.notes.append(f"Open amount = '{fields['gross_amount']}' − '{fields['amount_paid']}'.")
            if mapping.get("blank_paid_is_zero"):
                check.notes.append("ASSUMPTION (you chose this): a blank 'amount paid' means nothing has been paid.")
            else:
                check.notes.append("Rows with a blank 'amount paid' are excluded (unknown is not zero).")
        else:
            check.notes.append(f"Open amount = '{fields.get('gross_amount')}' (no paid or balance column mapped).")
            check.warnings.append("No paid or balance column: part payments cannot be seen.")
        if not fields.get("status"):
            check.warnings.append("No status column: paid invoices can only be recognised by a zero balance.")
    if dataset == "jobs":
        if fields.get("unit_cost") and not fields.get("quantity"):
            check.errors.append("'Cost per unit' needs a 'Quantity' column: ClearView never treats a unit cost as a job's total cost.")
        if fields.get("unit_cost") and fields.get("quantity"):
            check.notes.append(f"Job cost = '{fields['unit_cost']}' × '{fields['quantity']}'.")
            if fields.get("total_cost"):
                check.notes.append(f"Cross-check: rows where that product differs from '{fields['total_cost']}' by more than 0.5% are excluded.")
        elif fields.get("total_cost"):
            check.notes.append(f"Job cost = '{fields['total_cost']}'.")
        check.notes.append(f"Margin % = (revenue − cost) ÷ revenue, computed by ClearView from '{fields.get('revenue')}'.")
        if fields.get("margin_pct"):
            check.warnings.append(f"'{fields['margin_pct']}' is a percentage. It is shown beside the computed margin for comparison and is never used as profit.")
    if dataset == "cash_plan":
        if fields.get("direction"):
            check.notes.append(f"Direction from '{fields['direction']}': in / receipt / credit = money in; out / payment / debit = money out.")
        else:
            check.notes.append("No direction column: negative amounts are money out, positive amounts are money in.")
    if dataset == "pnl":
        check.notes.append("Lines under income headings add to revenue; lines under cost-of-sales and expense headings "
                           "are costs. Total and profit lines are used only to cross-check ClearView's own sums.")
    if dataset == "collections":
        check.notes.append("Each line is one payer type. Its figures are used exactly as stated; no dates are read or "
                           "invented — when pending money arrives comes only from the collection cycle you choose.")
    if not fields.get("status") and dataset in ("cash_plan", "jobs"):
        check.notes.append("No status column: every row is treated as open.")
    return check
