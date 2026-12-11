"""30-day cash-buffer forecast and 'test a decision' scenarios, checked against hand-worked numbers."""
from datetime import timedelta
from decimal import Decimal

import pytest

from clearview import ingest
from clearview.cashdesk import Scenario, forecast, run_scenario
from clearview.normalize import normalize
from conftest import TODAY, xlsx

D = lambda n: TODAY + timedelta(days=n)  # noqa: E731
LEDGER = ["Ref", "Party", "Due", "Amount", "Paid"]
LMAP = {"fields": {"reference": "Ref", "party": "Party", "due_date": "Due", "gross_amount": "Amount", "amount_paid": "Paid"},
        "currency": {"mode": "fixed", "value": "AED"}, "date_order": "dmy", "closed_statuses": ["paid"]}
PMAP = {"fields": {"date": "Date", "description": "What", "amount": "Amount", "direction": "Dir"},
        "currency": {"mode": "fixed", "value": "AED"}, "date_order": "dmy", "closed_statuses": ["cancelled"]}


@pytest.fixture
def books():
    data = xlsx({
        "AR": [LEDGER, ["R1", "Cust A", D(3), 4000, 0], ["R2", "Cust B", D(-5), 2500, 0]],
        "AP": [LEDGER, ["P1", "Supp A", D(1), 6000, 0], ["P2", "Supp B", D(-2), 1500, 0]],
        "Plan": [["Date", "What", "Dir", "Amount"], [D(10), "Salaries", "Out", 7000], [D(40), "Rent", "Out", 9000],
                 [D(-1), "Old", "Out", 100]],
    })
    rd = lambda s: ingest.read_sheet(data, "b.xlsx", s)  # noqa: E731
    return (normalize(rd("AR"), "receivables", LMAP), normalize(rd("AP"), "payables", LMAP),
            normalize(rd("Plan"), "cash_plan", PMAP))


def base(books):
    r, p, c = books
    return forecast(TODAY, Decimal("10000"), Decimal("5000"), "AED", 30, r, p, c)


def test_hand_checked_baseline(books):
    f = base(books)
    bal = {d.day: d.balance for d in f.days}
    assert bal[D(0)] == Decimal("8500")    # overdue bill P2 assumed paid today
    assert bal[D(1)] == Decimal("2500")    # P1
    assert bal[D(3)] == Decimal("6500")    # R1 received on its due date
    assert bal[D(10)] == Decimal("-500")   # salaries
    assert f.low.balance == Decimal("-500") and f.low.day == D(10)
    assert f.first_shortfall.day == D(1)
    assert len(f.days) == 30 and f.end.balance == Decimal("-500")


def test_overdue_receipts_not_assumed_and_outside_rows_listed(books):
    f = base(books)
    assert [c.label for c in f.candidates] == ["Cust B R2"]
    reasons = " | ".join(x["reason"] for x in f.left_out)
    assert "not assumed collected" in reasons and "after the forecast window" in reasons and "before the forecast start" in reasons


def test_opening_balance_is_required(books):
    with pytest.raises(ValueError):
        forecast(TODAY, None, None, "AED", 30, *books)


def test_collect_overdue_scenario(books):
    f = base(books)
    c = run_scenario(f, Scenario("collect_overdue", f.candidates[0].key, on=D(2)))
    assert c.test.low.balance == Decimal("2000") and c.low_change == Decimal("2500")
    assert "SCENARIO (not real)" in c.test.assumptions[-1]


def test_delay_receipt_scenario(books):
    f = base(books)
    key = next(e.key for e in f.events if e.dataset == "receivables")
    c = run_scenario(f, Scenario("delay_receipt", key, days=10))
    assert c.test.low.balance == Decimal("-4500") and c.test.low.day == D(10)
    assert {d.day: d.balance for d in c.test.days}[D(13)] == Decimal("-500")


def test_reschedule_bill_scenario(books):
    f = base(books)
    key = next(e.key for e in f.events if e.dataset == "payables" and e.day == D(1))
    c = run_scenario(f, Scenario("reschedule_bill", key, on=D(20)))
    assert c.test.first_shortfall.day == D(20)
    assert {d.day: d.balance for d in c.test.days}[D(10)] == Decimal("5500")


def test_loan_scenario_adds_drawdown_and_instalments(books):
    r, p, cp = books
    f = forecast(TODAY, Decimal("10000"), Decimal("5000"), "AED", 45, r, p, cp)
    c = run_scenario(f, Scenario("short_term_loan", "loan", on=D(5), amount=Decimal("12000"), rate=0.0, months=12))
    bal = {d.day: d.balance for d in c.test.days}
    assert bal[D(5)] == bal[D(4)] + Decimal("12000")
    inst = [e for e in c.test.events if "instalment" in e.label]
    assert len(inst) == 1 and inst[0].amount == Decimal("-1000") and inst[0].day == D(36)  # one month after drawdown
    short = run_scenario(base(books), Scenario("short_term_loan", "loan", on=D(5), amount=Decimal("12000"), months=12))
    assert not [e for e in short.test.events if "instalment" in e.label]  # outside a 30-day window


def test_scenarios_never_mutate_the_baseline(books):
    f = base(books)
    before = [(d.day, d.balance) for d in f.days], list(f.events)
    run_scenario(f, Scenario("collect_overdue", f.candidates[0].key, on=D(2)))
    run_scenario(f, Scenario("reschedule_bill", next(e.key for e in f.events if e.dataset == "payables"), on=D(25)))
    assert ([(d.day, d.balance) for d in f.days], list(f.events)) == before


def test_invalid_scenarios_rejected(books):
    f = base(books)
    with pytest.raises(ValueError):
        run_scenario(f, Scenario("delay_receipt", "nope", days=3))
    pay = next(e.key for e in f.events if e.dataset == "payables")
    with pytest.raises(ValueError):
        run_scenario(f, Scenario("delay_receipt", pay, days=3))
    with pytest.raises(ValueError):
        run_scenario(f, Scenario("reschedule_bill", pay, on=D(-3)))


def test_sandbox_story_numbers():
    """The sandbox: AED 18,000 overdue from two customers, AED 12,500 due to suppliers this week."""
    from clearview import desk, sandbox
    wb = sandbox.workbook(TODAY)
    data = {}
    for ds in ("receivables", "payables", "cash_plan", "jobs"):
        sheet, m = sandbox.mapping(ds)
        data[ds] = normalize(ingest.read_sheet(wb, sandbox.FILENAME, sheet), ds, m)
    dk = desk.build(data, {"min_cash_buffer": sandbox.MIN_BUFFER}, Decimal(sandbox.OPENING_BALANCE), TODAY)
    assert dk.kpis["overdue_receivables"].value == Decimal("18000")
    assert dk.kpis["payables_week"].value == Decimal("12500")
    assert dk.kpis["cash_low"].value == Decimal("14500")
    fixed = run_scenario(dk.forecast, Scenario("collect_overdue", dk.forecast.candidates[0].key, on=D(3)))
    assert fixed.test.first_shortfall is None  # collecting INV-2041 keeps cash above the buffer
