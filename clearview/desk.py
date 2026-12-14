"""The Weekly Decision Desk: one deterministic answer to 'what needs my attention this week?'."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .audit import canonical
from .cashdesk import Forecast, forecast
from .kpi import (KPI, Completeness, cash_buffer, completeness, job_margin, money, overdue_receivables,
                  payables_this_week, receivables_this_week, settings_with_defaults)
from .normalize import Normalized


@dataclass
class Action:
    priority: int
    text: str
    kpi: str
    rows: list[dict] = field(default_factory=list)


@dataclass
class Desk:
    as_of: date
    settings: dict
    kpis: dict[str, KPI]
    forecast: Forecast | None
    completeness: Completeness
    actions: list[Action]
    gaps: list[str]
    sources: list[str]
    evidence: str = ""
    opening: Decimal | None = None   # today's bank balance as entered by a person (never assumed)
    verdict: object = None   # verdict.Verdict: profitable vs cash timing, in plain words (derived, not signed)

    def digest(self) -> str:
        """Fingerprint of the numbers on the desk; recorded when the owner signs off."""
        body = {k: (str(v.value) if v.value is not None else None, [(r.get("source"), r.get("row")) for r in v.rows])
                for k, v in self.kpis.items()}
        body["evidence"] = self.evidence
        body["as_of"] = self.as_of.isoformat()
        # Thresholds decide which rows are flagged, so changing them must also invalidate a sign-off.
        body["settings"] = {k: str(self.settings.get(k)) for k in sorted(self.settings)}
        if self.forecast is not None:
            body["opening"] = str(self.forecast.opening)
        return hashlib.sha256(canonical(body).encode()).hexdigest()

    def facts(self) -> dict:
        """The only numbers a briefing (template or AI) is allowed to use."""
        cur = self.settings["base_currency"]
        f = {"as_of": self.as_of.strftime("%d %b %Y"), "currency": cur,
             "completeness_pct": self.completeness.pct, "rows_used": self.completeness.used,
             "rows_excluded": self.completeness.problems, "rows_other_currency": self.completeness.other_currency,
             "horizon_days": self.settings["horizon_days"], "week_days": self.settings["week_days"]}
        for key, k in self.kpis.items():
            f[key] = {"title": k.title, "value": None if k.value is None else str(k.value.quantize(Decimal("1")) if k.unit != "%" else k.value),
                      "unit": k.unit, "headline": k.headline, "severity": k.severity,
                      "count": len(k.rows), "parties": k.extra.get("parties", [])[:5]}
        if self.forecast is not None:
            ex = self.kpis["cash_low"].extra
            f["cash_low"].update({"low_date": ex["low_date"].strftime("%d %b"),
                                  "buffer": None if self.forecast.buffer is None else str(self.forecast.buffer.quantize(Decimal("1"))),
                                  "gap": None if ex["gap"] is None or ex["gap"] <= 0 else str(ex["gap"].quantize(Decimal("1")))})
        f["gaps"] = self.gaps
        f["actions"] = [a.text for a in self.actions]
        return f


def build(datasets: dict[str, Normalized | None], settings: dict | None, opening: Decimal | None,
          as_of: date, frozen: dict | None = None, opening_on: date | None = None) -> Desk:
    s = settings_with_defaults(settings)
    cur = s["base_currency"]
    rec, pay, plan, jobs = (datasets.get(k) for k in ("receivables", "payables", "cash_plan", "jobs"))
    buffer = None if s["min_cash_buffer"] is None else Decimal(str(s["min_cash_buffer"]))
    gaps: list[str] = []
    fc = None
    if opening is None:
        gaps.append("No opening bank balance entered, so there is no cash forecast.")
        missing = f"Enter today's bank balance to see the {s['horizon_days']}-day forecast."
    elif not any((rec, pay, plan)):
        gaps.append("No customer, supplier or planned-cash sheet confirmed, so the forecast has nothing to project.")
        missing = "Confirm at least one sheet in Data & Mapping."
    else:
        fc = forecast(as_of, opening, buffer, cur, s["horizon_days"], rec, pay, plan, s["overdue_payables_today"], opening_on)
        missing = ""
    kpis = {
        "overdue_receivables": overdue_receivables(rec, as_of, s),
        "receivables_week": receivables_this_week(rec, as_of, s),
        "payables_week": payables_this_week(pay, as_of, s),
        "cash_low": cash_buffer(fc, s, missing),
    }
    margin, discount = job_margin(jobs, s)
    kpis["job_margin"], kpis["discount"] = margin, discount
    comp = completeness(datasets, cur)

    for name, label in (("receivables", "customer invoices"), ("payables", "supplier bills"),
                        ("cash_plan", "planned cash movements"), ("jobs", "job cards")):
        if name == "jobs" and datasets.get("pnl") is not None:
            continue   # a P&L already answers the profit question
        if datasets.get(name) is None:
            gaps.append(f"No {label} sheet confirmed yet.")
    if comp.problems:
        gaps.append(f"{comp.problems} rows were excluded because a value was missing, unreadable or contradictory. "
                    "They are listed under each card — they are unknown, not zero.")
    if comp.other_currency:
        gaps.append(f"{comp.other_currency} rows are in other currencies and are not converted or added to {cur} totals.")
    if buffer is None:
        gaps.append("No minimum cash buffer set, so shortfalls cannot be flagged.")
    if fc is not None and fc.left_out:
        gaps.append(f"{len(fc.left_out)} dated rows are outside the forecast (overdue, outside the window or other currency).")

    stale = opening is not None and opening_on is not None and opening_on < as_of
    if stale:
        gaps.insert(0, f"The bank balance was entered for {opening_on:%d %b %Y}, {(as_of - opening_on).days} day(s) ago. "
                       "The forecast starts from it as if it were today's: enter today's balance.")
    actions: list[Action] = []
    if stale:
        actions.append(Action(0, f"Update today's bank balance: the forecast still starts from the {opening_on:%d %b} figure.",
                              "cash_low"))
    k = kpis["cash_low"]
    if k.severity == "alert":
        actions.append(Action(1, f"Cash is forecast to fall below your buffer on {fc.first_shortfall.day:%a %d %b} "
                                 f"(lowest {money(k.value, cur)} on {k.extra['low_date']:%d %b}). Test a decision before acting.",
                              "cash_low"))
    k = kpis["overdue_receivables"]
    if k.rows:
        top = sorted(k.rows, key=lambda r: -r["amount"])[:3]
        actions.append(Action(2, "Chase overdue receipts: " + "; ".join(
            f"{r['party']} {r['reference'] or ''} {money(r['amount'], cur)} ({r['days_overdue']} days late)" for r in top) + ".",
            "overdue_receivables", top))
    k = kpis["payables_week"]
    if k.rows:
        actions.append(Action(3, f"Plan supplier payments of {money(k.value, cur)} due by "
                                 f"{as_of + timedelta(days=s['week_days'] - 1):%a %d %b}.",
                              "payables_week", k.rows))
    if kpis["job_margin"].rows:
        actions.append(Action(4, f"Review {len(kpis['job_margin'].rows)} jobs below your {s['margin_floor_pct']}% margin floor.",
                              "job_margin", kpis["job_margin"].rows[:5]))
    if kpis["discount"].rows:
        actions.append(Action(5, f"Check {len(kpis['discount'].rows)} jobs with discounts above {s['discount_ceiling_pct']}%.",
                              "discount", kpis["discount"].rows[:5]))
    if comp.problems:
        actions.append(Action(6, f"Fix or confirm {comp.problems} excluded rows in the source sheets, then re-upload.", "data"))
    if frozen:
        gaps.insert(0, f"Forecast frozen by {frozen.get('frozen_by')} at {frozen.get('frozen_at')}: the frozen line is "
                       "shown for comparison only; the figures on this desk use the current verified data.")
    sources = sorted({n.source() for n in datasets.values() if n is not None})
    # Identical totals can conceal changed counterparties, timing or exclusions.
    evidence = hashlib.sha256()
    evidence.update(canonical([opening_on, frozen]).encode())
    for key, data in sorted(datasets.items()):
        if data is not None:
            evidence.update(canonical([key, data.to_json()]).encode())
    desk = Desk(as_of, s, kpis, fc, comp, sorted(actions, key=lambda a: a.priority), gaps, sources, evidence.hexdigest())
    desk.opening = opening
    from .verdict import build as verdict
    desk.verdict = verdict(desk, datasets)
    return desk
