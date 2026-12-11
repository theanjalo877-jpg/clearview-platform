"""Mixed currencies are flagged, never added together, never silently converted."""
from decimal import Decimal

from clearview import ingest, kpi
from clearview.mapping import validate
from clearview.normalize import normalize
from conftest import TODAY, xlsx

HEAD = ["Bill", "Supplier", "Due", "Amount (AED)", "Currency"]


def t(rows):
    return ingest.read_sheet(xlsx({"Bills": [HEAD] + rows}), "b.xlsx", "Bills")


FIELDS = {"reference": "Bill", "party": "Supplier", "due_date": "Due", "gross_amount": "Amount (AED)"}


def test_currency_is_required():
    tb = t([])
    assert not validate("payables", {"fields": FIELDS, "currency": {}, "date_order": "dmy"}, tb.columns).ok


def test_fixed_currency_conflicting_with_header_is_refused():
    tb = t([])
    check = validate("payables", {"fields": FIELDS, "currency": {"mode": "fixed", "value": "USD"}, "date_order": "dmy"}, tb.columns)
    assert any("says AED" in e for e in check.errors)


def test_mixed_currencies_warned_and_kept_out_of_aed_totals():
    m = {"fields": FIELDS, "currency": {"mode": "column", "value": "Currency"}, "date_order": "dmy", "closed_statuses": []}
    n = normalize(t([["B1", "S1", TODAY, 1000, "AED"], ["B2", "S2", TODAY, 2000, "USD"], ["B3", "S3", TODAY, 300, "EUR"]]),
                  "payables", m)
    assert any("Amounts are never added across currencies" in w for w in n.warnings)
    k = kpi.payables_this_week(n, TODAY, kpi.settings_with_defaults({}))
    assert k.value == Decimal("1000")
    assert sorted(e["reason"] for e in k.excluded if e["kind"] == "currency") == [
        "in EUR — not converted to AED", "in USD — not converted to AED"]


def test_cell_currency_conflicting_with_row_currency_excludes_row():
    m = {"fields": FIELDS, "currency": {"mode": "column", "value": "Currency"}, "date_order": "dmy", "closed_statuses": []}
    n = normalize(t([["B1", "S1", TODAY, "USD 500", "AED"], ["B2", "S2", TODAY, "AED 700", "AED"]]), "payables", m)
    assert [r.values["reference"] for r in n.records] == ["B2"]
    assert "written in USD but the row currency is AED" in n.excluded[0].reasons[0]


def test_blank_or_unknown_currency_cell_excluded():
    m = {"fields": FIELDS, "currency": {"mode": "column", "value": "Currency"}, "date_order": "dmy", "closed_statuses": []}
    n = normalize(t([["B1", "S1", TODAY, 10, None], ["B2", "S2", TODAY, 10, "ZZZ"]]), "payables", m)
    assert not n.records and len(n.problems) == 2
