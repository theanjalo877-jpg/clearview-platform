"""Weekly Decision Desk KPIs. Each KPI carries its formula, source rows, excluded rows and assumptions."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .cashdesk import Forecast
from .normalize import Normalized

DEFAULT_SETTINGS = {
    "base_currency": "AED",
    "week_days": 7,
    "horizon_days": 30,
    "min_cash_buffer": None,      # a person must set it; there is no invented default
    "margin_floor_pct": 20,       # alert when a job's computed margin is below this
    "discount_ceiling_pct": 10,   # alert when a job's discount is above this share of list price
    "overdue_payables_today": True,
    "collection_cycle": None,     # how customers pay: healthcare | b2b | retail | custom (None = not chosen yet)
    "maker_checker": True,        # in a team, someone other than the uploader verifies (an Owner may turn it off)
}

# Industry & collection cycle → forecast window long enough that expected payouts are never cut off at day 30.
CYCLES = {
    "healthcare": {"label": "Healthcare / Insurance Claims · 60–90 Days", "days": 90, "payer": "insurance",
                   "note": "insurance settlement"},
    "b2b": {"label": "Contracting & B2B Trade · 30–60 Days", "days": 60, "payer": "credit",
            "note": "customer credit terms"},
    "retail": {"label": "Retail & Hospitality · Immediate POS", "days": 30, "payer": "cash",
               "note": "card and cash settlement"},
    "custom": {"label": "Custom", "days": None, "payer": "credit", "note": "your customers' payment terms"},
}


def settings_with_defaults(settings: dict | None) -> dict:
    merged = dict(DEFAULT_SETTINGS)
    merged.update({k: v for k, v in (settings or {}).items() if k in DEFAULT_SETTINGS})
    return merged


def D(value) -> Decimal | None:
    return None if value is None or value == "" else Decimal(str(value))


@dataclass
class KPI:
    key: str
    title: str
    value: Decimal | None
    unit: str                      # AED | % | count | date
    headline: str
    formula: str
    period: str
    severity: str                  # alert | watch | ok | unknown
    sources: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)       # rows that make up the number
    excluded: list[dict] = field(default_factory=list)   # rows left out, with reasons
    assumptions: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        def enc(v):
            if isinstance(v, Decimal):
                return str(v)
            if isinstance(v, date):
                return v.isoformat()
            if isinstance(v, dict):
                return {k: enc(x) for k, x in v.items()}
            if isinstance(v, list):
                return [enc(x) for x in v]
            return v
        return {k: enc(v) for k, v in self.__dict__.items()}


def money(value: Decimal | None, currency: str = "AED") -> str:
    if value is None:
        return "Unknown"
    sign = "−" if value < 0 else ""
    return f"{sign}{currency} {abs(value):,.0f}"


def _excluded(n: Normalized | None, base: str) -> list[dict]:
    if n is None:
        return []
    out = [{"source": n.source(), "row": e.row, "reason": "; ".join(e.reasons), "kind": e.kind} for e in n.excluded if e.kind == "problem"]
    out += [{"source": n.source(), "row": r.row, "reason": f"in {r.currency} — not converted to {base}", "kind": "currency"}
            for r in n.records if r.currency != base]
    return out


def _line(n: Normalized, r, as_of: date) -> dict:
    v = r.values
    due = v.get("due_date")
    return {"source": n.source(), "row": r.row, "party": v.get("party"), "reference": v.get("reference"),
            "due_date": due, "days_overdue": (as_of - due).days if due and due < as_of else 0,
            "amount": v["open_amount"], "currency": r.currency, "assumptions": r.assumptions}


def _ledger_kpi(n: Normalized | None, key: str, title: str, as_of: date, s: dict, select, describe: str) -> KPI:
    base = s["base_currency"]
    week_end = as_of + timedelta(days=s["week_days"] - 1)
    period = f"as of {as_of:%d %b %Y}" if key == "overdue_receivables" else f"{as_of:%d %b} – {week_end:%d %b %Y}"
    if n is None:
        return KPI(key, title, None, base, "No confirmed sheet yet — map one in Data & Mapping.", describe, period, "unknown")
    rows = [_line(n, r, as_of) for r in n.records if r.currency == base and select(r.values["due_date"], as_of, week_end)]
    rows.sort(key=lambda x: (x["due_date"], -x["amount"]))
    total = sum((x["amount"] for x in rows), Decimal(0))
    excl = _excluded(n, base)
    parties = sorted({x["party"] for x in rows})
    if rows:
        who = ", ".join(parties[:3]) + (f" and {len(parties) - 3} more" if len(parties) > 3 else "")
        headline = f"{money(total, base)} across {len(rows)} invoice{'s' * (len(rows) != 1)} ({who})."
    else:
        headline = f"Nothing in {base} for this period."
    if excl:
        headline += f" {len(excl)} row{'s' * (len(excl) != 1)} could not be counted."
    severity = "alert" if rows and key == "overdue_receivables" else ("watch" if rows else "ok")
    assumptions = list(n.warnings) + sorted({a for x in rows for a in x["assumptions"]})
    return KPI(key, title, total, base, headline, describe, period, severity, [n.source()], rows, excl, assumptions,
               {"parties": parties})


def overdue_receivables(n, as_of, s) -> KPI:
    return _ledger_kpi(n, "overdue_receivables", "Overdue customer receipts", as_of, s,
                       lambda due, today, end: due < today,
                       "Σ open amount of customer invoices with due date before today, in the base currency. "
                       "Open amount = balance, or gross − paid, as confirmed in the mapping.")


def receivables_this_week(n, as_of, s) -> KPI:
    return _ledger_kpi(n, "receivables_week", "Customer receipts due this week", as_of, s,
                       lambda due, today, end: today <= due <= end,
                       "Σ open amount of customer invoices due from today to the end of the week.")


def payables_this_week(n, as_of, s) -> KPI:
    k = _ledger_kpi(n, "payables_week", "Supplier payments due (incl. overdue)", as_of, s,
                    lambda due, today, end: due <= end,
                    "Σ open amount of supplier bills due on or before the end of the week, including overdue bills.")
    if k.rows:
        overdue = [x for x in k.rows if x["days_overdue"] > 0]
        if overdue:
            k.headline += f" {len(overdue)} already overdue."
        k.severity = "alert" if overdue else "watch"
    return k


def cash_buffer(f: Forecast | None, s: dict, reason_missing: str = "") -> KPI:
    base = s["base_currency"]
    title = f"Lowest cash balance, next {s['horizon_days']} days"
    if f is None:
        return KPI("cash_low", title, None, base, reason_missing or "Enter today's bank balance to see the forecast.",
                   "Opening balance + Σ dated money in − Σ dated money out, day by day.", f"next {s['horizon_days']} days", "unknown")
    low = f.low
    buffer = f.buffer
    gap = None if buffer is None else buffer - low.balance
    if buffer is None:
        severity, tail = "unknown", " Set a minimum cash buffer in Settings to get an alert."
    elif low.balance < buffer:
        first = f.first_shortfall
        severity = "alert"
        tail = f" Below your {money(buffer, base)} buffer from {first.day:%a %d %b} (short by up to {money(gap, base)})."
    else:
        severity, tail = "ok", f" Stays above your {money(buffer, base)} buffer."
    ins, outs = f.totals()
    rows = [{"source": e.source, "row": e.row, "date": e.day, "label": e.label, "amount": e.amount,
             "currency": base, "note": e.note} for e in sorted(f.events, key=lambda e: (e.day, e.key))]
    return KPI("cash_low", title, low.balance, base, f"{money(low.balance, base)} on {low.day:%a %d %b}." + tail,
               "Balance(day) = opening balance + Σ money in − Σ money out up to that day. "
               "Lowest point = minimum over the window.",
               f"{f.as_of:%d %b} – {f.end.day:%d %b %Y}", severity,
               sorted({e.source for e in f.events}), rows,
               [{"source": x["source"], "row": x["row"], "reason": x["reason"], "kind": "forecast"} for x in f.left_out],
               list(f.assumptions),
               {"low_date": low.day, "gap": gap, "money_in": ins, "money_out": outs, "end_balance": f.end.balance})


def job_margin(n: Normalized | None, s: dict, start: date | None = None, end: date | None = None) -> list[KPI]:
    base = s["base_currency"]
    floor, ceiling = Decimal(str(s["margin_floor_pct"])), Decimal(str(s["discount_ceiling_pct"]))
    if n is None:
        # Two cards, always: the desk unpacks (margin, discount) even before a job sheet exists.
        return [KPI("job_margin", "Job margin (computed)", None, "%", "No confirmed job sheet yet.", "", "", "unknown"),
                KPI("discount", "Discounts given", None, "%", "No confirmed job sheet yet.", "", "", "unknown")]
    recs = [r for r in n.records if r.currency == base and (start is None or r.values["date"] >= start)
            and (end is None or r.values["date"] <= end)]
    rng = n.date_range("date")
    period = f"{rng[0]:%d %b} – {rng[1]:%d %b %Y}" if rng else ""
    revenue = sum((r.values["revenue"] for r in recs), Decimal(0))
    cost = sum((r.values["cost"] for r in recs), Decimal(0))
    pct = ((revenue - cost) / revenue * 100).quantize(Decimal("0.1")) if revenue else None
    mapping = n.mapping["fields"]
    cost_formula = (f"'{mapping['unit_cost']}' × '{mapping['quantity']}'" if mapping.get("unit_cost") else f"'{mapping.get('total_cost')}'")
    low = []
    for r in recs:
        v = r.values
        line = {"source": n.source(), "row": r.row, "reference": v.get("reference"), "category": v.get("category"),
                "date": v["date"], "revenue": v["revenue"], "cost": v["cost"], "margin_pct": v["margin_pct_computed"],
                "sheet_margin_pct": v.get("margin_pct"), "currency": r.currency}
        if v["margin_pct_computed"] < floor:
            low.append(line)
    excl = _excluded(n, base)
    sev = "unknown" if pct is None else ("alert" if pct < floor else ("watch" if low else "ok"))
    headline = (f"{pct}% overall on {money(revenue, base)} revenue; {len(low)} of {len(recs)} jobs below your {floor}% floor."
                if pct is not None else "No usable jobs in the period.")
    margin = KPI("job_margin", "Job margin (computed)", pct, "%", headline,
                 f"Margin % = (Σ revenue − Σ cost) ÷ Σ revenue. Cost per job = {cost_formula}. "
                 "Any margin % typed in the sheet is shown for comparison only.",
                 period, sev, [n.source()], sorted(low, key=lambda x: x["margin_pct"]), excl,
                 [f"Margin floor {floor}% is your setting (Settings › Thresholds)."] + list(n.warnings),
                 {"revenue": revenue, "cost": cost, "jobs": len(recs)})
    # Discounts: only rows where the discount is known count; blanks are reported, not zeroed.
    known = [r for r in recs if r.values.get("discount") is not None]
    unknown = [r for r in recs if r.values.get("discount") is None]
    if not mapping.get("discount"):
        disc = KPI("discount", "Discounts given", None, "%", "No discount column mapped.", "", period, "unknown")
    else:
        given = sum((r.values["discount"] for r in known), Decimal(0))
        list_price = sum((r.values["revenue"] + r.values["discount"] for r in known), Decimal(0))
        share = (given / list_price * 100).quantize(Decimal("0.1")) if list_price else None
        high = []
        for r in known:
            lp = r.values["revenue"] + r.values["discount"]
            p = (r.values["discount"] / lp * 100).quantize(Decimal("0.1")) if lp else None
            if p is not None and p > ceiling:
                high.append({"source": n.source(), "row": r.row, "reference": r.values.get("reference"),
                             "date": r.values["date"], "discount": r.values["discount"], "list_price": lp,
                             "discount_pct": p, "currency": r.currency})
        excl_d = excl + [{"source": n.source(), "row": r.row, "reason": "discount blank (unknown, not zero)", "kind": "problem"}
                         for r in unknown]
        headline = (f"{share}% of list price ({money(given, base)}); {len(high)} jobs above your {ceiling}% ceiling."
                    if share is not None else "No jobs with a known discount.")
        if unknown:
            headline += f" {len(unknown)} job{'s have' if len(unknown) != 1 else ' has'} no discount value."
        disc = KPI("discount", "Discounts given", share, "%", headline,
                   "Discount % = Σ discount ÷ Σ (revenue + discount), over jobs where the discount is known.",
                   period, "unknown" if share is None else ("watch" if high else "ok"), [n.source()],
                   sorted(high, key=lambda x: -x["discount_pct"]), excl_d,
                   [f"Discount ceiling {ceiling}% is your setting (Settings › Thresholds)."])
    return [margin, disc]


@dataclass
class Completeness:
    total: int = 0
    used: int = 0
    problems: int = 0
    by_rule: int = 0
    other_currency: int = 0
    per_sheet: list[dict] = field(default_factory=list)

    @property
    def pct(self) -> int:
        considered = self.total - self.by_rule
        return round(100 * self.used / considered) if considered else 100

    def badge(self) -> str:
        return (f"Data completeness {self.pct}% · {self.used} rows used · {self.problems} excluded for data problems · "
                f"{self.other_currency} in other currencies · {self.by_rule} closed/paid left out")


def completeness(datasets: dict[str, Normalized | None], base: str) -> Completeness:
    c = Completeness()
    for name, n in datasets.items():
        if n is None:
            continue
        other = sum(1 for r in n.records if r.currency != base)
        used = len(n.records) - other
        probs = len(n.problems)
        rule = len(n.excluded) - probs
        c.total += n.total_rows
        c.used += used
        c.problems += probs
        c.by_rule += rule
        c.other_currency += other
        c.per_sheet.append({"dataset": name, "source": n.source(), "rows": n.total_rows, "used": used,
                            "excluded": probs, "closed": rule, "other_currency": other})
    return c
