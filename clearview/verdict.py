"""The Executive Verdict: is the business profitable, and is a cash dip a loss or just collection timing?

A real owner saw a red dip in the cash forecast and thought the clinic was losing money. It was profitable;
80% of its income is paid by insurers 60–90 days later. The verdict puts the two questions side by side, in
plain words, using only figures already on the desk (P&L or job sheet for profit; open receivables, the forecast
and the owner's buffer for timing). It never invents a number: anything it cannot know is said to be unknown,
and an estimate is labelled as one.
"""
from __future__ import annotations

import re

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .kpi import CYCLES
from .pnl import summary_of

ZERO = Decimal(0)


def aed(value: Decimal | None, cur: str = "AED", sign: bool = False) -> str:
    if value is None:
        return "Unknown"
    v = Decimal(value).quantize(Decimal("1"))
    s = "+" if sign and v > 0 else ("−" if v < 0 else "")
    return f"{s}{cur} {abs(v):,.0f}"


@dataclass
class Verdict:
    tone: str                       # calm | timing | act | unknown
    headline: str
    profit: Decimal | None = None
    profit_label: str = "Operating Profit"
    profit_status: str = "Unknown"  # Healthy | Thin | Loss | Unknown
    profit_source: str = ""
    revenue: Decimal | None = None
    margin_pct: Decimal | None = None
    awaiting: Decimal | None = None
    awaiting_note: str = ""
    awaiting_source: str = ""
    insurance_share: Decimal | None = None
    mix_source: str = ""                    # where the insurance share comes from when the P&L does not say
    currency: str = "AED"
    cash_out_month: Decimal | None = None   # costs paid in cash per month (P&L, without depreciation / provisions)
    cash_gap_month: Decimal | None = None   # of which not covered by money received at the time
    cycle: str | None = None
    cycle_label: str = ""
    cycle_days: int | None = None
    buffer: Decimal | None = None
    payroll: Decimal | None = None
    payroll_source: str = ""
    low: Decimal | None = None
    low_day: date | None = None
    below_buffer: bool = False
    recovers_on: date | None = None
    lines: list[str] = field(default_factory=list)
    # Trust panel: what the file states, what the owner typed, and what follows only from the chosen cycle.
    confirmed: list[dict] = field(default_factory=list)     # {"label", "value", "source"}
    inputs: list[dict] = field(default_factory=list)        # {"label", "value", "source"}
    assumptions: list[dict] = field(default_factory=list)   # {"label", "text"}
    cash_collected: Decimal | None = None
    expenses: Decimal | None = None
    awaiting_dated: bool = False     # True only when every awaited amount has its own due date in the file

    @property
    def profit_line(self) -> str:
        if self.profit is None:
            return f"{self.profit_label}: not yet known — add a P&L or job-costing sheet"
        return f"{self.profit_label}: {aed(self.profit, sign=True)} ({self.profit_status})"

    @property
    def timing_line(self) -> str:
        parts = []
        if self.awaiting:
            parts.append(f"{aed(self.awaiting)} is awaiting {self.awaiting_note}")
        if self.buffer:
            parts.append(f"maintain {aed(self.buffer)} buffer for upcoming payroll" if self.payroll
                         else f"maintain your {aed(self.buffer)} safety buffer")
        if not parts:
            return "Cash Timing Note: add open customer invoices or claims and today's bank balance to see collection timing"
        return "Cash Timing Note: " + " — ".join(parts)

    @property
    def summary(self) -> str:
        return f"{self.profit_line} · {self.timing_line}"

    def to_facts(self) -> dict:
        def j(items):
            return [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in i.items()} for i in items]
        return {"tone": self.tone, "headline": self.headline, "profit": None if self.profit is None else str(self.profit),
                "profit_status": self.profit_status, "awaiting": None if self.awaiting is None else str(self.awaiting),
                "buffer": None if self.buffer is None else str(self.buffer), "summary": self.summary,
                "confirmed": j(self.confirmed), "inputs": j(self.inputs), "assumptions": j(self.assumptions)}


def _profit(datasets: dict, cur: str) -> tuple[Decimal | None, Decimal | None, str, str, dict | None]:
    pnl = datasets.get("pnl")
    if pnl is not None and any(r.currency == cur for r in pnl.records):
        s = summary_of(pnl.records, cur)
        return s["net"], s["income"], "Operating Profit", f"P&L summary · {pnl.source()}", s
    jobs = datasets.get("jobs")
    if jobs is not None:
        rows = [r for r in jobs.records if r.currency == cur and r.values.get("cost") is not None]
        if rows:
            revenue = sum((r.values["revenue"] for r in rows), ZERO)
            cost = sum((r.values["cost"] for r in rows), ZERO)
            return revenue - cost, revenue, "Job Gross Profit", f"job sheet · {jobs.source()} (before overheads)", None
    return None, None, "Operating Profit", "", None


def build(desk, datasets: dict) -> Verdict:
    s = desk.settings
    cur = s["base_currency"]
    cycle = s.get("collection_cycle")
    spec = CYCLES.get(cycle) if cycle else None
    v = Verdict("unknown", "")
    v.currency = cur
    v.cycle, v.cycle_label = cycle, spec["label"] if spec else ""
    v.cycle_days = (spec["days"] if spec and spec["days"] else s["horizon_days"]) if spec else None

    v.profit, v.revenue, v.profit_label, v.profit_source, pnl = _profit(datasets, cur)
    coll = None
    if datasets.get("collections") is not None and any(r.currency == cur for r in datasets["collections"].records):
        from .collections_summary import summary_of as collections_summary
        coll = collections_summary(datasets["collections"].records, cur)
    if v.profit is not None:
        if v.revenue:
            v.margin_pct = (v.profit / v.revenue * 100).quantize(Decimal("0.1"))
        v.profit_status = ("Loss" if v.profit < 0 else "Thin" if v.margin_pct is not None and v.margin_pct < 5
                           else "Healthy")
    if not (pnl and pnl["income"]) and coll and coll["billed"]:
        v.insurance_share = (coll["by_channel"].get("insurance", {}).get("billed", ZERO) / coll["billed"] * 100
                             ).quantize(Decimal("0.1"))
    if pnl and pnl["income"] and not (pnl["by_channel"]["insurance"] or pnl["by_channel"]["credit"]):
        # The P&L lines do not say who pays; a breakdown of the same income with an Insurance column does.
        from .breakdown import income_mix
        mix = income_mix(datasets.get("breakdowns"), pnl["income"], cur)
        if mix:
            pnl = {**pnl, "by_channel": {**pnl["by_channel"], "insurance": mix["insurance"],
                                         "other": pnl["income"] - mix["insurance"]}}
            v.mix_source = f"'{mix['column']}' column of '{mix['table']}' ({mix['source']})"
    if pnl and pnl["income"]:
        v.insurance_share = (pnl["by_channel"]["insurance"] / pnl["income"] * 100).quantize(Decimal("0.1"))

    # Money already earned but not yet collected.
    payer_note = {"insurance": "insurance settlement", "credit": "customer payment", "cash": "card settlement"}
    days = f"{v.cycle_days}-day " if v.cycle_days and cycle != "retail" else ""
    rec = datasets.get("receivables")
    if rec is not None:
        open_rows = [r for r in rec.records if r.currency == cur]
        if open_rows:
            v.awaiting = sum((r.values["open_amount"] for r in open_rows), ZERO)
            payer = spec["payer"] if spec else ("insurance" if v.insurance_share and v.insurance_share >= 50 else "credit")
            v.awaiting_note = days + payer_note.get(payer, "customer payment")
            v.awaiting_source = f"{len(open_rows)} open items · {rec.source()}"
    elif coll is not None and (coll["by_channel"].get("insurance", {}).get("pending", ZERO)
                               + coll["by_channel"].get("credit", {}).get("pending", ZERO)) > 0:
        ins = coll["by_channel"].get("insurance", {}).get("pending", ZERO)
        cred = coll["by_channel"].get("credit", {}).get("pending", ZERO)
        v.awaiting = ins + cred
        payer = "insurance" if ins >= cred else "credit"
        v.awaiting_note = days + payer_note[payer]
        v.awaiting_source = f"stated in the report · {datasets['collections'].source()}"
    elif pnl is not None and v.cycle_days:
        delayed = pnl["by_channel"]["insurance"] + pnl["by_channel"]["credit"]
        period = (datasets["pnl"].mapping or {}).get("period_days")
        if delayed > 0 and period:
            share = min(Decimal(1), Decimal(v.cycle_days) / Decimal(period))
            v.awaiting = (delayed * share).quantize(Decimal("1"))
            v.awaiting_note = days + ("insurance settlement" if pnl["by_channel"]["insurance"] >= pnl["by_channel"]["credit"]
                                      else "customer payment")
            v.awaiting_source = (f"estimate from the P&L: its {period} days of insurance and credit income, all still unpaid "
                                 f"because they pay after about {v.cycle_days} days; add an open-claims sheet for the exact figure"
                                 if v.cycle_days >= period else
                                 f"estimate from the P&L: insurance and credit income × {v.cycle_days} of its {period} days; "
                                 "add an open-claims sheet for the exact figure")

    v.buffer = None if s["min_cash_buffer"] is None else Decimal(str(s["min_cash_buffer"]))
    plan = datasets.get("cash_plan")
    if plan is not None:
        pay = [r for r in plan.records if r.currency == cur and r.values["amount"] < 0
               and any(w in str(r.values.get("description", "")).lower() for w in ("salar", "wage", "payroll", "wps", "staff"))]
        upcoming = [r for r in pay if r.values["date"] >= desk.as_of]
        if upcoming:
            nxt = min(upcoming, key=lambda r: r.values["date"])
            v.payroll, v.payroll_source = -nxt.values["amount"], f"next payroll on {nxt.values['date']:%d %b} · {plan.source()}"
    if v.payroll is None and pnl and pnl["payroll"] and (datasets["pnl"].mapping or {}).get("period_days"):
        months = Decimal((datasets["pnl"].mapping or {})["period_days"]) / Decimal("30.4")
        v.payroll = (pnl["payroll"] / max(months, Decimal(1))).quantize(Decimal("1"))
        v.payroll_source = "monthly average from the P&L; the file does not give a pay date"

    fc = desk.forecast
    if fc is not None:
        low = fc.low
        v.low, v.low_day = low.balance, low.day
        floor = v.buffer if v.buffer is not None else ZERO
        v.below_buffer = low.balance < floor
        if v.below_buffer:
            after = [d for d in fc.days if d.day > low.day and d.balance >= floor]
            v.recovers_on = after[0].day if after else None

    # The plain-English answer.
    if v.profit is None:
        v.tone = "unknown"
        v.headline = "Profitability is not known yet — add a P&L or job-costing sheet to separate profit from cash timing."
    elif v.profit < 0:
        v.tone = "act"
        v.headline = (f"The figures show an operating loss of {aed(-v.profit)}. This is a profitability issue, "
                      "not only a collection-timing one.")
    elif v.below_buffer:
        v.tone = "timing"
        covered = v.awaiting is not None and v.low is not None and v.awaiting >= (v.buffer or ZERO) - v.low
        v.headline = ("Your business is profitable. The dip in the cash line is collection timing, not a loss"
                      + (": money already earned is still being settled." if covered else "."))
    else:
        v.tone = "calm"
        v.headline = ("Your business is profitable and cash stays above your safety buffer."
                      if v.buffer is not None and fc is not None else "Your business is profitable.")

    if v.profit is not None:
        v.lines.append(f"{v.profit_label} {aed(v.profit, sign=True)}"
                       + (f" on {aed(v.revenue)} income ({v.margin_pct}% margin)" if v.revenue else "")
                       + f" — from the {v.profit_source}.")
    if v.insurance_share is not None and v.insurance_share > 0:
        v.lines.append(f"{v.insurance_share}% of income is paid by health insurers, who settle claims later than cash patients"
                       + (f" (from the {v.mix_source})." if v.mix_source else "."))
    _monthly_cash(v, datasets, pnl)
    if v.awaiting:
        v.lines.append(f"{aed(v.awaiting)} is earned but still awaiting {v.awaiting_note} ({v.awaiting_source}).")
    if fc is not None and v.low is not None:
        line = f"Lowest forecast balance {aed(v.low)} on {v.low_day:%a %d %b}"
        if v.below_buffer:
            line += (f", below your {aed(v.buffer)} buffer" if v.buffer is not None else ", below zero")
            line += (f"; back above it by {v.recovers_on:%d %b} as payments settle." if v.recovers_on
                     else f"; it does not recover inside the {fc.horizon}-day window.")
        else:
            line += "."
        v.lines.append(line)
    elif fc is None:
        v.lines.append("Enter today's bank balance to see when cash is tight.")
    if v.payroll:
        v.lines.append(("Monthly payroll" if "P&L" in v.payroll_source else "Upcoming payroll")
                       + f" ≈ {aed(v.payroll)} ({v.payroll_source}).")
    if v.cycle_days and fc is not None and fc.horizon < v.cycle_days:
        v.lines.append(f"The forecast covers {fc.horizon} days but customers pay in up to {v.cycle_days}: "
                       f"payouts after day {fc.horizon} are not shown.")
    _trust(v, desk, datasets, pnl, coll, spec, cur)
    return v


NON_CASH = re.compile(r"\b(depreciat\w*|amorti[sz]\w*|provision\w*|impairment|write[- ]?offs?|bad debts?)\b", re.I)


def _monthly_cash(v: Verdict, datasets: dict, pnl: dict | None) -> None:
    """The month in cash terms, from the P&L alone: what leaves the bank, and how much of it is covered by money
    received at once rather than by insurers or credit customers paying later."""
    period = ((datasets.get("pnl").mapping or {}).get("period_days") if datasets.get("pnl") is not None else None)
    if not pnl or not period or not pnl["income"]:
        return
    months = max(Decimal(period) / Decimal("30.4"), Decimal(1)) if period > 31 else Decimal(1)
    cur = v.currency
    lines = [r for r in datasets["pnl"].records if r.currency == cur and r.values["section"] != "income"]
    non_cash = sum((r.values["amount"] for r in lines if NON_CASH.search(r.values["line"])), ZERO)
    costs = pnl["cost"] + pnl["expense"]
    cash_out = ((costs - non_cash) / months).quantize(Decimal("1"))
    v.cash_out_month = cash_out
    parts = []
    if pnl["payroll"]:
        parts.append(f"payroll {aed(pnl['payroll'] / months, cur)}")
    if pnl["rent"]:
        parts.append(f"rent {aed(pnl['rent'] / months, cur)}")
    line = f"Each month about {aed(cash_out, cur)} leaves the bank for costs" + (f" ({', '.join(parts)})" if parts else "")
    if non_cash:
        line += (f"; {aed(non_cash / months, cur)} of the P&L costs (depreciation, provisions) is not cash paid out")
    v.lines.append(line + ".")
    delayed = pnl["by_channel"]["insurance"] + pnl["by_channel"]["credit"]
    if delayed > 0 and v.cycle_days:
        at_once = ((pnl["income"] - delayed) / months).quantize(Decimal("1"))
        need = cash_out - at_once
        if need > 0:
            v.cash_gap_month = need
            v.lines.append(f"Only {aed(at_once, cur)} of a month's income is received at the time; the rest is paid by "
                           f"insurers or credit customers about {v.cycle_days} days later. So each month "
                           f"{aed(need, cur)} of costs depends on earlier claims being paid on time — if they are late or "
                           "rejected, that is the cash you must cover from the bank.")


def _trust(v: Verdict, desk, datasets: dict, pnl: dict | None, coll: dict | None, spec: dict | None, cur: str) -> None:
    """Confirmed file figures / your inputs / cycle timing assumptions — nothing appears in two groups."""
    s = desk.settings
    src = {k: (n.source() if n is not None else "") for k, n in datasets.items()}
    if pnl is not None:
        v.expenses = pnl["cost"] + pnl["expense"]
        v.confirmed += [
            {"label": "Revenue (income lines)", "value": pnl["income"], "source": src["pnl"]},
            {"label": "Operating Expenses (cost of sales + overheads)", "value": v.expenses, "source": src["pnl"]},
            {"label": "Net Operating Profit", "value": pnl["net"], "source": src["pnl"]},
        ]
    elif v.profit is not None:
        v.confirmed.append({"label": v.profit_label, "value": v.profit, "source": v.profit_source})
    if coll is not None:
        v.cash_collected = coll["collected"]
        v.confirmed.append({"label": "Cash Collected", "value": coll["collected"], "source": src["collections"]})
        for kind, label in (("insurance", "Insurance Claims Pending"), ("credit", "Credit Customers Pending")):
            pending = coll["by_channel"].get(kind, {}).get("pending")
            if pending:
                v.confirmed.append({"label": label, "value": pending, "source": src["collections"]})
    rec = datasets.get("receivables")
    if rec is not None and any(r.currency == cur for r in rec.records):
        v.awaiting_dated = True
        v.confirmed.append({"label": "Open claims / invoices (each with its own due date)", "value": v.awaiting,
                            "source": src["receivables"]})

    bank = getattr(desk, "opening", None)
    v.inputs.append({"label": "Today's bank balance", "value": None if bank is None else Decimal(str(bank)),
                     "source": "entered by you" if bank is not None else "not entered — ClearView never assumes one"})
    if v.buffer is not None:
        v.inputs.append({"label": "Safety buffer floor", "value": v.buffer, "source": "entered by you"})
    if spec:
        v.inputs.append({"label": "Industry & collection cycle", "value": None, "source": spec["label"]})

    if v.awaiting and not v.awaiting_dated:
        if spec and spec["days"]:
            lo = {90: 60, 60: 30}.get(spec["days"])
            window = f"{lo}–{spec['days']}" if lo else f"up to {spec['days']}"
            what = {"insurance": "Insurance Payout", "credit": "Customer Payment", "cash": "Card Settlement"}[spec["payer"]]
            v.assumptions.append({"label": f"{window} Day {what}",
                                  "text": f"The report states {aed(v.awaiting)} pending but gives no settlement dates. "
                                          f"ClearView assumes it arrives within {window} days because you selected "
                                          f"“{spec['label']}”. Change the cycle and this timing changes; the pending "
                                          "figure does not."})
        else:
            v.assumptions.append({"label": "Settlement timing unknown",
                                  "text": f"{aed(v.awaiting)} is pending with no dates in the file. Choose your Industry & "
                                          "Collection Cycle to see when it is likely to arrive — ClearView will not guess."})
    if v.awaiting is not None and "estimate" in v.awaiting_source:
        v.assumptions.append({"label": "Pending amount estimated from the P&L",
                              "text": f"No open-claims or collections table was found, so {aed(v.awaiting)} = "
                                      f"{v.awaiting_source.removeprefix('estimate: ')}."})
    if v.payroll is not None and v.payroll_source.startswith("average"):
        v.assumptions.append({"label": "Monthly payroll averaged",
                              "text": f"{aed(v.payroll)} = the P&L's payroll lines divided by the months in the period "
                                      "(no payroll dates in the file)."})
