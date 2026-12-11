"""NaN / blank / placeholder values are excluded and reported — never counted as 0."""
from datetime import timedelta
from decimal import Decimal

from clearview import ingest, kpi
from clearview.normalize import normalize
from conftest import TODAY, xlsx

HEAD = ["Invoice No", "Customer", "Due Date", "Gross Amount", "Amount Received", "Currency"]
MAP = {"fields": {"reference": "Invoice No", "party": "Customer", "due_date": "Due Date",
                  "gross_amount": "Gross Amount", "amount_paid": "Amount Received"},
       "currency": {"mode": "column", "value": "Currency"}, "date_order": "dmy", "closed_statuses": ["paid"]}


def table(rows):
    data = xlsx({"Invoices": [HEAD] + rows})
    return ingest.read_sheet(data, "t.xlsx", "Invoices")


def test_blank_and_placeholder_amounts_are_excluded_with_reasons():
    d = TODAY - timedelta(days=5)
    n = normalize(table([
        ["A1", "Alpha", d, 1000, 0, "AED"],
        ["A2", "Beta", d, None, 0, "AED"],
        ["A3", "Gamma", d, "n/a", 0, "AED"],
        ["A4", "Delta", d, "TBC", 0, "AED"],
        ["A5", "Eps", d, float("nan"), 0, "AED"],
        ["A6", "Zeta", d, 500, None, "AED"],
    ]), "receivables", MAP)
    assert [r.row for r in n.records] == [2]
    reasons = {e.row: " ".join(e.reasons) for e in n.excluded}
    assert set(reasons) == {3, 4, 5, 6, 7}
    assert "blank" in reasons[3] and "'n/a'" in reasons[4] and "'TBC'" in reasons[5]
    assert "unknown, not zero" in reasons[7]
    k = kpi.overdue_receivables(n, TODAY, kpi.settings_with_defaults({}))
    assert k.value == Decimal("1000")          # not 1000 + 0 + 0 … pretending the unknowns were zero
    assert len(k.excluded) == 5
    assert "5 rows could not be counted" in k.headline


def test_blank_paid_as_zero_only_when_explicitly_chosen():
    d = TODAY - timedelta(days=2)
    rows = [["A1", "Alpha", d, 800, None, "AED"]]
    assert normalize(table(rows), "receivables", MAP).records == []
    n = normalize(table(rows), "receivables", {**MAP, "blank_paid_is_zero": True})
    assert n.records[0].values["open_amount"] == Decimal("800")
    assert "your setting" in n.records[0].assumptions[0]


def test_blank_due_date_and_blank_party_excluded():
    n = normalize(table([["A1", "Alpha", None, 100, 0, "AED"], ["A2", None, TODAY, 100, 0, "AED"]]), "receivables", MAP)
    assert not n.records
    assert any("due date is blank" in e.reasons for e in n.excluded)
    assert any("no customer/supplier name" in e.reasons for e in n.excluded)


def test_completeness_badge_counts():
    d = TODAY
    n = normalize(table([["A1", "Alpha", d, 100, 0, "AED"], ["A2", "B", d, None, 0, "AED"],
                         ["A3", "C", d, 100, 0, "USD"], ["A4", "D", d, 100, 100, "AED"]]), "receivables", MAP)
    c = kpi.completeness({"receivables": n}, "AED")
    assert (c.used, c.problems, c.other_currency, c.by_rule) == (1, 1, 1, 1)
    assert c.pct == 33
    assert "1 excluded for data problems" in c.badge()


def test_duplicate_references_set_aside_not_double_counted():
    d = TODAY
    n = normalize(table([["X9", "Alpha", d, 100, 0, "AED"], ["X9", "Alpha", d, 100, 0, "AED"], ["X10", "B", d, 50, 0, "AED"]]),
                  "receivables", MAP)
    assert [r.values["reference"] for r in n.records] == ["X10"]
    assert any("share a reference" in w for w in n.warnings)
    assert all("more than one row" in e.reasons[0] for e in n.problems)


def test_json_round_trip_keeps_decimals_and_dates():
    n = normalize(table([["A1", "Alpha", TODAY, "1,234.56", 0, "AED"]]), "receivables", MAP)
    from clearview.normalize import Normalized
    back = Normalized.from_json(n.to_json())
    assert back.records[0].values["open_amount"] == Decimal("1234.56")
    assert back.records[0].values["due_date"] == TODAY
