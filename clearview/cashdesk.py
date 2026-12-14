"""30-day cash buffer forecast and 'test a decision' scenarios.

Deterministic and pure: the same inputs always give the same answer, and a scenario never edits
the uploaded workbook or the stored records. It returns a new forecast to compare with the baseline.
The forecast is an estimate built only from dated rows in the confirmed sheets.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from .normalize import Normalized


@dataclass(frozen=True)
class Event:
    key: str          # stable id: dataset:sheet:row
    day: date
    amount: Decimal   # + money in, − money out
    label: str
    dataset: str
    source: str       # file › sheet
    row: int
    note: str = ""


@dataclass
class Day:
    day: date
    balance: Decimal
    events: list[Event]


@dataclass
class Forecast:
    as_of: date
    horizon: int
    opening: Decimal
    buffer: Decimal | None
    currency: str
    days: list[Day]
    events: list[Event]
    left_out: list[dict]          # dated rows that did not go into the forecast, with the reason
    candidates: list[Event]       # overdue receipts a person could test collecting
    assumptions: list[str]

    @property
    def low(self) -> Day:
        return min(self.days, key=lambda d: (d.balance, d.day))

    @property
    def end(self) -> Day:
        return self.days[-1]

    @property
    def shortfall_days(self) -> list[Day]:
        return [d for d in self.days if self.buffer is not None and d.balance < self.buffer]

    @property
    def first_shortfall(self) -> Day | None:
        days = self.shortfall_days
        return days[0] if days else None

    def fingerprint(self) -> str:
        """Identifies the inputs of this forecast, so a saved scenario is never shown against different data."""
        body = [self.as_of.isoformat(), self.horizon, str(self.opening), str(self.buffer), self.currency,
                sorted((e.key, e.day.isoformat(), str(e.amount), e.label, e.source) for e in self.events),
                sorted((e.key, e.day.isoformat(), str(e.amount), e.label, e.source) for e in self.candidates)]
        return hashlib.sha256(json.dumps(body, separators=(",", ":")).encode()).hexdigest()

    def totals(self) -> tuple[Decimal, Decimal]:
        ins = sum((e.amount for e in self.events if e.amount > 0), Decimal(0))
        outs = sum((-e.amount for e in self.events if e.amount < 0), Decimal(0))
        return ins, outs


def build_events(as_of: date, horizon: int, currency: str, receivables: Normalized | None = None,
                 payables: Normalized | None = None, cash_plan: Normalized | None = None,
                 overdue_payables_today: bool = True) -> tuple[list[Event], list[dict], list[Event], list[str]]:
    end = as_of + timedelta(days=horizon - 1)
    events: list[Event] = []
    left_out: list[dict] = []
    candidates: list[Event] = []
    assumptions = [
        f"Forecast covers {as_of:%d %b %Y} to {end:%d %b %Y} in {currency} only; other currencies are not converted.",
        "Customer invoices are assumed to be received on their due date. Overdue customer invoices are NOT assumed to be collected.",
    ]
    if overdue_payables_today:
        assumptions.append("Overdue supplier bills are assumed to be paid today (the cautious view).")
    else:
        assumptions.append("Overdue supplier bills are left out of the forecast (your setting).")

    def skip(n: Normalized, r, reason: str):
        left_out.append({"source": n.source(), "row": r.row, "dataset": n.dataset, "reason": reason})

    for n, sign in ((receivables, 1), (payables, -1)):
        if n is None:
            continue
        for r in n.records:
            v = r.values
            key = f"{n.dataset}:{n.sheet}:{r.row}"
            label = f"{v.get('party')} {v.get('reference') or ''}".strip()
            if r.currency != currency:
                skip(n, r, f"in {r.currency}, not converted")
                continue
            due = v["due_date"]
            amount = sign * v["open_amount"]
            if due < as_of:
                if sign > 0:
                    candidates.append(Event(key, due, amount, label, n.dataset, n.source(), r.row, f"overdue since {due:%d %b}"))
                    skip(n, r, f"overdue since {due:%d %b %Y}; not assumed collected")
                elif overdue_payables_today:
                    events.append(Event(key, as_of, amount, label, n.dataset, n.source(), r.row, f"overdue since {due:%d %b}; assumed paid today"))
                else:
                    skip(n, r, "overdue; left out by your setting")
            elif due > end:
                skip(n, r, f"due {due:%d %b %Y}, after the forecast window")
            else:
                events.append(Event(key, due, amount, label, n.dataset, n.source(), r.row))
    if cash_plan is not None:
        for r in cash_plan.records:
            v = r.values
            key = f"cash_plan:{cash_plan.sheet}:{r.row}"
            if r.currency != currency:
                skip(cash_plan, r, f"in {r.currency}, not converted")
            elif v["date"] < as_of:
                skip(cash_plan, r, f"dated {v['date']:%d %b %Y}, before the forecast start")
            elif v["date"] > end:
                skip(cash_plan, r, f"dated {v['date']:%d %b %Y}, after the forecast window")
            else:
                events.append(Event(key, v["date"], v["amount"], v.get("description") or "Planned movement",
                                    "cash_plan", cash_plan.source(), r.row))
    return events, left_out, candidates, assumptions


def project(as_of: date, horizon: int, opening: Decimal, buffer: Decimal | None, currency: str,
            events: list[Event], left_out=None, candidates=None, assumptions=None) -> Forecast:
    end = as_of + timedelta(days=horizon - 1)
    by_day: dict[date, list[Event]] = {}
    for e in events:
        if as_of <= e.day <= end:
            by_day.setdefault(e.day, []).append(e)
    balance = opening
    days = []
    for i in range(horizon):
        d = as_of + timedelta(days=i)
        todays = sorted(by_day.get(d, []), key=lambda e: (e.amount, e.key))
        balance += sum((e.amount for e in todays), Decimal(0))
        days.append(Day(d, balance, todays))
    inside = [e for e in events if as_of <= e.day <= end]
    return Forecast(as_of, horizon, opening, buffer, currency, days, inside, list(left_out or []),
                    list(candidates or []), list(assumptions or []))


def forecast(as_of: date, opening: Decimal, buffer: Decimal | None = None, currency: str = "AED", horizon: int = 30,
             receivables=None, payables=None, cash_plan=None, overdue_payables_today: bool = True,
             opening_on: date | None = None) -> Forecast:
    if opening is None:
        raise ValueError("An opening bank balance is required; ClearView does not assume one.")
    events, left_out, candidates, assumptions = build_events(as_of, horizon, currency, receivables, payables, cash_plan,
                                                             overdue_payables_today)
    on = opening_on or as_of
    if on < as_of:
        assumptions.insert(0, f"Opening balance {currency} {opening:,.2f} was entered for {on:%d %b %Y}, {(as_of - on).days} "
                              f"day(s) before this forecast starts. Money received or paid since then is not reflected: "
                              f"enter today's bank balance for a reliable forecast.")
    else:
        assumptions.insert(0, f"Opening balance {currency} {opening:,.2f} entered by a person for {on:%d %b %Y}.")
    return project(as_of, horizon, opening, buffer, currency, events, left_out, candidates, assumptions)


# ---- scenarios --------------------------------------------------------------

SCENARIO_KINDS = {
    "delay_receipt": "Delay a customer receipt",
    "collect_overdue": "Collect an overdue invoice",
    "reschedule_bill": "Reschedule a supplier bill",
    "short_term_loan": "Take a short-term loan",
}


@dataclass
class Scenario:
    kind: str
    key: str
    days: int = 0
    on: date | None = None
    amount: Decimal | None = None   # loan principal
    rate: float = 0.0               # loan annual % rate
    months: int = 0                 # loan term

    def to_json(self) -> dict:
        return {"kind": self.kind, "key": self.key, "days": self.days, "on": self.on.isoformat() if self.on else None,
                "amount": None if self.amount is None else str(self.amount), "rate": self.rate, "months": self.months}

    def describe(self, base: Forecast) -> str:
        event = next((e for e in base.events + base.candidates if e.key == self.key), None)
        name = event.label if event else self.key
        if self.kind == "delay_receipt":
            return f"Assume {name} pays {self.days} days later than its due date."
        if self.kind == "collect_overdue":
            return f"Assume overdue invoice {name} is collected on {self.on:%d %b %Y}."
        if self.kind == "short_term_loan":
            return (f"Assume a loan of {base.currency} {self.amount:,.0f} is received on {self.on:%d %b %Y} at "
                    f"{self.rate:g}% a year over {self.months} months (first instalment one month later).")
        return f"Assume supplier bill {name} is paid on {self.on:%d %b %Y} instead."


@dataclass
class Comparison:
    scenario: Scenario
    label: str
    base: Forecast
    test: Forecast
    changed: list[tuple[Event | None, Event | None]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def low_change(self) -> Decimal:
        return self.test.low.balance - self.base.low.balance

    @property
    def end_change(self) -> Decimal:
        return self.test.end.balance - self.base.end.balance


def run_scenario(base: Forecast, scenario: Scenario) -> Comparison:
    events = list(base.events)
    changed = []
    warnings: list[str] = []
    end = base.days[-1].day
    if scenario.kind == "short_term_loan":
        from .loans import loan_schedule
        if (scenario.amount is None or not Decimal(str(scenario.amount)).is_finite()
                or not 0 < scenario.amount < 10**14 or scenario.months <= 0):
            raise ValueError("Enter a loan amount and a term.")
        if scenario.on is None or not base.as_of <= scenario.on <= end:
            raise ValueError("Choose a drawdown date in the forecast window.")
        first = date(scenario.on.year + scenario.on.month // 12, scenario.on.month % 12 + 1, 1)
        first = first.replace(day=min(scenario.on.day, 28))
        added = [Event("loan:drawdown", scenario.on, scenario.amount, "Loan drawdown (scenario)", "scenario", "scenario", 0,
                       "scenario: hypothetical loan")]
        for i, (due, payment, *_rest) in enumerate(loan_schedule(float(scenario.amount), scenario.rate, scenario.months, first), 1):
            added.append(Event(f"loan:instalment:{i}", due, -Decimal(str(payment)), f"Loan instalment {i} (scenario)",
                               "scenario", "scenario", 0, "scenario: hypothetical loan"))
        events = events + added
        changed = [(None, e) for e in added if e.day <= end]
        later = [e for e in added if e.day > end]
        if later:
            warnings.append(f"{len(later)} of {len(added) - 1} instalments fall after {end:%d %b %Y}, outside this forecast; "
                            f"they are still owed ({base.currency} {sum(-e.amount for e in later):,.0f}).")
    elif scenario.kind == "collect_overdue":
        event = next((e for e in base.candidates if e.key == scenario.key), None)
        if event is None:
            raise ValueError("That invoice is not an overdue customer invoice in this forecast.")
        if scenario.on is None or scenario.on < base.as_of:
            raise ValueError("Choose a collection date on or after the forecast start.")
        new = replace(event, day=scenario.on, note=f"scenario: collected {scenario.on:%d %b}")
        events.append(new)
        changed.append((None, new))
    else:
        event = next((e for e in base.events if e.key == scenario.key), None)
        if event is None:
            raise ValueError("That row is not in the forecast window.")
        if scenario.kind == "delay_receipt":
            if event.amount <= 0 or event.dataset != "receivables":
                raise ValueError("Only customer receipts can be delayed in this test.")
            if scenario.days <= 0:
                raise ValueError("Choose a delay of at least one day.")
            new = replace(event, day=event.day + timedelta(days=scenario.days), note=f"scenario: {scenario.days} days late")
        elif scenario.kind == "reschedule_bill":
            if event.dataset != "payables":
                raise ValueError("Only supplier bills can be rescheduled in this test.")
            if scenario.on is None or scenario.on < base.as_of:
                raise ValueError("Choose a payment date on or after the forecast start.")
            new = replace(event, day=scenario.on, note=f"scenario: moved to {scenario.on:%d %b}")
        else:
            raise ValueError(f"Unknown scenario '{scenario.kind}'.")
        events = [new if e.key == event.key else e for e in events]
        changed.append((event, new))
        if new.day > end:
            what = "receipt" if scenario.kind == "delay_receipt" else "payment"
            warnings.append(f"This moves the {what} of {base.currency} {abs(new.amount):,.0f} to {new.day:%d %b %Y}, after the "
                            f"forecast ends on {end:%d %b %Y}: it drops out of these figures but has not gone away.")
    label = scenario.describe(base)
    test = project(base.as_of, base.horizon, base.opening, base.buffer, base.currency, events,
                   base.left_out, base.candidates, base.assumptions + ["SCENARIO (not real): " + label])
    return Comparison(scenario, label, base, test, changed, warnings)
