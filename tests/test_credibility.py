"""Credibility: hand-worked figures and invariants that a plausible-looking but wrong answer would break."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from clearview import briefing, ingest
from clearview.cashdesk import Scenario, forecast, run_scenario
from clearview.desk import build
from clearview.kpi import job_margin, settings_with_defaults
from clearview.loans import loan_schedule
from clearview.normalize import normalize
from clearview.values import parse_amount
from conftest import TODAY, xlsx

D = lambda n: TODAY + timedelta(days=n)  # noqa: E731
FIXED = {"currency": {"mode": "fixed", "value": "AED"}, "date_order": "dmy", "closed_statuses": ["paid", "cancelled"]}
LMAP = {"fields": {"reference": "Ref", "party": "Party", "due_date": "Due", "gross_amount": "Amount"}, **FIXED}
PMAP = {"fields": {"date": "Date", "description": "What", "amount": "Amount", "direction": "Dir"}, **FIXED}
JMAP = {"fields": {"reference": "Job", "date": "Date", "revenue": "Revenue", "total_cost": "Cost", "discount": "Disc"}, **FIXED}


def ledger(rows, dataset="receivables", currency_col=False):
    head = ["Ref", "Party", "Due", "Amount"] + (["Cur"] if currency_col else [])
    m = dict(LMAP)
    if currency_col:
        m = {**LMAP, "currency": {"mode": "column", "value": "Cur"}}
    return normalize(ingest.read_sheet(xlsx({"S": [head] + rows}), "f.xlsx", "S"), dataset, m)


def plan(rows):
    return normalize(ingest.read_sheet(xlsx({"S": [["Date", "What", "Dir", "Amount"]] + rows}), "p.xlsx", "S"), "cash_plan", PMAP)


@pytest.fixture
def books():
    rec = ledger([["R1", "Alpha", D(3), 4000], ["R2", "Beta", D(-5), 2500], ["R3", "Gamma", D(45), 999]])
    pay = ledger([["P1", "Supp A", D(1), 6000], ["P2", "Supp B", D(-2), 1500]], "payables")
    cash = plan([[D(10), "Salaries", "Out", 7000], [D(20), "Grant", "In", 3000]])
    return rec, pay, cash


def base(books, opening="10000", buffer="5000", horizon=30, opening_on=None):
    r, p, c = books
    return forecast(TODAY, Decimal(opening), Decimal(buffer), "AED", horizon, r, p, c, True, opening_on)


# ---- forecast invariants ------------------------------------------------------------------

def test_forecast_conserves_money(books):
    f = base(books)
    assert len(f.days) == 30 and f.days[0].day == TODAY and f.end.day == D(29)
    assert f.end.balance == f.opening + sum(e.amount for e in f.events)
    running = f.opening
    for d in f.days:   # each day's balance = previous balance + that day's movements, no more, no less
        running += sum(e.amount for e in d.events)
        assert d.balance == running
    assert f.low.balance == min(d.balance for d in f.days)


def test_forecast_hand_worked(books):
    f = base(books)
    bal = {d.day: d.balance for d in f.days}
    # day 0: 10000 − 1500 overdue bill assumed paid today; day 1: −6000; day 3: +4000; day 10: −7000; day 20: +3000
    assert bal[D(0)] == 8500 and bal[D(1)] == 2500 and bal[D(3)] == 6500 and bal[D(10)] == -500 and bal[D(29)] == 2500
    assert f.low.balance == -500 and f.low.day == D(10)
    assert f.first_shortfall.day == D(1)
    # overdue receipt is a candidate, never assumed collected; the receipt after the window is left out
    assert [e.key.split(":")[-1] for e in f.candidates] == ["3"]
    assert any("after the forecast window" in x["reason"] for x in f.left_out)


def test_collecting_an_overdue_invoice_moves_exactly_that_amount(books):
    f = base(books)
    c = run_scenario(f, Scenario("collect_overdue", f.candidates[0].key, on=D(5)))
    diff = {d.day: t.balance - d.balance for d, t in zip(f.days, c.test.days)}
    assert all(v == 0 for day, v in diff.items() if day < D(5))
    assert all(v == 2500 for day, v in diff.items() if day >= D(5))
    assert c.low_change == 2500 and not c.warnings


def test_moving_a_bill_past_the_window_is_flagged_not_hidden(books):
    f = base(books)
    bill = next(e for e in f.events if e.label.startswith("Supp A"))
    c = run_scenario(f, Scenario("reschedule_bill", bill.key, on=D(60)))
    assert c.end_change == 6000
    assert c.warnings and "drops out of these figures but has not gone away" in c.warnings[0]
    inside = run_scenario(f, Scenario("reschedule_bill", bill.key, on=D(12)))
    assert not inside.warnings and inside.end_change == 0


def test_loan_instalments_after_the_window_are_flagged(books):
    f = base(books)
    c = run_scenario(f, Scenario("short_term_loan", "loan", on=D(2), amount=Decimal("20000"), rate=9.0, months=6))
    assert c.test.days[2].balance - f.days[2].balance == 20000
    assert c.warnings and "instalments fall after" in c.warnings[0]


def test_scenario_never_edits_the_baseline(books):
    f = base(books)
    before = [(d.day, d.balance) for d in f.days], f.fingerprint()
    run_scenario(f, Scenario("delay_receipt", next(e for e in f.events if e.amount > 0).key, days=10))
    assert ([(d.day, d.balance) for d in f.days], f.fingerprint()) == before


def test_fingerprint_changes_with_any_input(books):
    a = base(books)
    assert a.fingerprint() == base(books).fingerprint()
    assert a.fingerprint() != base(books, opening="10001").fingerprint()
    assert a.fingerprint() != base(books, buffer="4000").fingerprint()
    assert a.fingerprint() != base(books, horizon=31).fingerprint()


# ---- the opening balance must be today's ---------------------------------------------------

def test_stale_opening_balance_is_flagged(books):
    r, p, c = books
    data = {"receivables": r, "payables": p, "cash_plan": c, "jobs": None}
    fresh = build(data, {"min_cash_buffer": 5000}, Decimal("10000"), TODAY, None, TODAY)
    stale = build(data, {"min_cash_buffer": 5000}, Decimal("10000"), TODAY, None, D(-9))
    assert not any("day(s) ago" in g for g in fresh.gaps)
    assert any("9 day(s) ago" in g for g in stale.gaps)
    assert stale.actions[0].text.startswith("Update today's bank balance")
    assert "9 day(s) before this forecast starts" in stale.forecast.assumptions[0]
    assert "entered by a person for" in fresh.forecast.assumptions[0]


# ---- loans -------------------------------------------------------------------------------------

@pytest.mark.parametrize("principal,rate,months", [(20000, 9.0, 6), (150000, 12.5, 36), (5000, 0.0, 5), (1000, 39.9, 60)])
def test_loan_schedule_matches_the_annuity_formula(principal, rate, months):
    rows = loan_schedule(principal, rate, months, D(30))
    r = rate / 1200
    expected = principal / months if r == 0 else principal * r / (1 - (1 + r) ** -months)
    assert all(abs(p - expected) <= 0.02 for _, p, *_ in rows[:-1])
    assert abs(sum(cap for _, _, cap, _, _ in rows) - principal) < 0.01
    assert rows[-1][4] == 0
    assert abs(sum(p for _, p, *_ in rows) - principal - sum(i for *_, i, _ in rows)) < 0.01


def test_known_loan_instalment():
    # 20,000 at 9% a year over 6 months: P·r ÷ (1 − (1 + r)^−n) with r = 0.0075, worked in exact fractions = 3,421.378…
    assert loan_schedule(20000, 9.0, 6, D(30))[0][1] == 3421.38


# ---- parsing must never guess --------------------------------------------------------------------

@pytest.mark.parametrize("cell,expected", [
    ("1,234.56", Decimal("1234.56")), ("1,23,456", Decimal("123456")), ("(2,500)", Decimal("-2500")),
    ("AED 1,000", Decimal("1000")), ("750-", Decimal("-750")), ("$ 12", Decimal("12")),
])
def test_unambiguous_amounts(cell, expected):
    assert parse_amount(cell)[0] == expected


@pytest.mark.parametrize("cell", ["1.234,56", "12,5", "1,2345", "1,234,56"])
def test_decimal_comma_is_reported_not_misread(cell):
    amount, _, problem = parse_amount(cell)
    assert amount is None and problem


def test_decimal_comma_rows_are_excluded_from_totals():
    rec = ledger([["R1", "Alpha", D(2), "1.234,56"], ["R2", "Beta", D(2), "1,000.00"]])
    assert [r.values["open_amount"] for r in rec.records] == [Decimal("1000.00")]
    assert "decimal mark" in rec.excluded[0].reasons[0]


# ---- margins, discounts, currencies --------------------------------------------------------------

def test_overall_margin_is_weighted_not_an_average_of_percentages():
    jobs = normalize(ingest.read_sheet(xlsx({"S": [["Job", "Date", "Revenue", "Cost", "Disc"],
                                                   ["J1", D(-1), 100, 50, 0], ["J2", D(-1), 1000, 900, 100]]}), "j.xlsx", "S"),
                     "jobs", JMAP)
    margin, disc = job_margin(jobs, settings_with_defaults({}))
    assert margin.value == Decimal("13.6")              # (1100 − 950) ÷ 1100, not (50% + 10%) ÷ 2 = 30%
    assert disc.value == Decimal("8.3")                 # 100 ÷ (1100 + 100)
    assert [r["reference"] for r in margin.rows] == ["J2"]   # only J2 is below the 20% floor


def test_desk_builds_before_any_job_sheet_exists():
    desk = build({"receivables": None, "payables": None, "cash_plan": None, "jobs": None}, {}, None, TODAY)
    assert desk.kpis["job_margin"].value is None and desk.kpis["discount"].severity == "unknown"


def test_other_currencies_are_never_added_to_aed():
    rec = ledger([["R1", "Alpha", D(2), 1000, "AED"], ["R2", "Beta", D(2), 5000, "USD"]], currency_col=True)
    desk = build({"receivables": rec, "payables": None, "cash_plan": None, "jobs": None}, {}, Decimal("0"), TODAY)
    assert desk.kpis["receivables_week"].value == 1000
    assert desk.completeness.other_currency == 1
    assert desk.forecast.end.balance == 1000


def test_duplicate_references_are_set_aside_not_double_counted():
    rec = ledger([["R1", "Alpha", D(2), 1000], ["R1", "Alpha", D(2), 1000], ["R2", "Beta", D(2), 300]])
    assert sum(r.values["open_amount"] for r in rec.records) == 300 and len(rec.problems) == 2


# ---- wording must match what is computed ---------------------------------------------------------

def test_horizon_setting_flows_into_every_label(books):
    r, p, c = books
    desk = build({"receivables": r, "payables": p, "cash_plan": c, "jobs": None}, {"horizon_days": 45}, Decimal("10000"), TODAY)
    assert len(desk.forecast.days) == 45
    assert "next 45 days" in briefing.template(desk, "en") and "45 يوماً" in briefing.template(desk, "ar")
    assert desk.kpis["cash_low"].title.endswith("next 45 days")
    empty = build({"receivables": None, "payables": None, "cash_plan": None, "jobs": None}, {"horizon_days": 60}, None, TODAY)
    assert empty.kpis["cash_low"].period == "next 60 days"


def test_frozen_forecast_wording_matches_behaviour(books):
    r, p, c = books
    desk = build({"receivables": r, "payables": p, "cash_plan": c, "jobs": None}, {}, Decimal("10000"), TODAY,
                 {"frozen_by": "Mariam", "frozen_at": "2026-12-01T09:00:00+00:00", "days": []})
    assert "shown for comparison only" in desk.gaps[0] and "are the frozen ones" not in desk.gaps[0]


def test_signoff_digest_covers_thresholds(books):
    r, p, c = books
    data = {"receivables": r, "payables": p, "cash_plan": c, "jobs": None}
    a = build(data, {"min_cash_buffer": 5000}, Decimal("10000"), TODAY)
    assert a.digest() == build(data, {"min_cash_buffer": 5000}, Decimal("10000"), TODAY).digest()
    assert a.digest() != build(data, {"min_cash_buffer": 9000}, Decimal("10000"), TODAY).digest()
    assert a.digest() != build(data, {"min_cash_buffer": 5000}, Decimal("12000"), TODAY).digest()


def test_ai_guard_rejects_any_invented_number(books):
    r, p, c = books
    desk = build({"receivables": r, "payables": p, "cash_plan": c, "jobs": None}, {"min_cash_buffer": 5000}, Decimal("10000"), TODAY)
    facts = desk.facts()
    assert briefing.guard(briefing.template(desk, "en"), facts)[0]
    assert briefing.guard(briefing.template(desk, "ar"), facts)[0]
    ok, stray = briefing.guard("Cash will dip to AED 12,345 next week.", facts)
    assert not ok and stray == ["12,345"]
    assert not briefing.guard("الرصيد ١٢٣٤٥ درهم", facts)[0]   # Arabic-Indic digits are checked too
