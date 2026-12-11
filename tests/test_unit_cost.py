"""unit_cost is multiplied by quantity, cross-checked against totals, and a margin % is never profit."""
from decimal import Decimal

from clearview import ingest, kpi
from clearview.mapping import suggest, validate
from clearview.normalize import normalize
from conftest import TODAY, xlsx

HEAD = ["Job", "Date", "Service", "Qty", "Unit Cost", "Total Cost", "Revenue", "Discount", "Margin %"]


def jobs(rows, fields=None):
    t = ingest.read_sheet(xlsx({"Jobs": [HEAD] + rows}), "j.xlsx", "Jobs")
    m = {"fields": fields or {"reference": "Job", "date": "Date", "category": "Service", "quantity": "Qty",
                              "unit_cost": "Unit Cost", "total_cost": "Total Cost", "revenue": "Revenue",
                              "discount": "Discount", "margin_pct": "Margin %"},
         "currency": {"mode": "fixed", "value": "AED"}, "date_order": "dmy", "closed_statuses": ["cancelled"]}
    return t, m


def test_suggestion_never_puts_unit_cost_in_total_cost():
    s = suggest("jobs", HEAD)
    assert s["fields"]["unit_cost"] == "Unit Cost"
    assert s["fields"]["total_cost"] == "Total Cost"
    s2 = suggest("jobs", ["Date", "Unit Cost", "Revenue"])
    assert "total_cost" not in s2["fields"]


def test_unit_cost_without_quantity_is_refused():
    t, m = jobs([], {"date": "Date", "unit_cost": "Unit Cost", "revenue": "Revenue"})
    check = validate("jobs", m, t.columns)
    assert not check.ok and any("never treats a unit cost" in e for e in check.errors)


def test_cost_is_unit_times_quantity():
    t, m = jobs([["J1", TODAY, "Brakes", 4, 220, None, 1650, 0, 47]])
    n = normalize(t, "jobs", m)
    v = n.records[0].values
    assert v["cost"] == Decimal("880") and v["margin"] == Decimal("770")
    assert v["margin_pct_computed"] == Decimal("46.7")


def test_mismatch_between_unit_x_qty_and_total_is_excluded():
    t, m = jobs([["J1", TODAY, "Body", 3, 520, 2400, 3900, 0, 38], ["J2", TODAY, "Oil", 6, 38, 228, 420, 0, 46]])
    n = normalize(t, "jobs", m)
    assert [r.values["reference"] for r in n.records] == ["J2"]
    assert "520 × quantity 3 = 1560, but total cost says 2400" in n.excluded[0].reasons[0]


def test_small_rounding_within_half_percent_is_accepted():
    t, m = jobs([["J1", TODAY, "Oil", 3, Decimal("33.33"), 100, 150, 0, None]])
    assert len(normalize(t, "jobs", m).records) == 1


def test_typed_margin_percent_is_never_used_as_profit():
    # Revenue 1000, cost 900: real margin 10%. The sheet claims "60" in a margin column.
    t, m = jobs([["J1", TODAY, "AC", 1, 900, 900, 1000, 0, 60]])
    n = normalize(t, "jobs", m)
    margin, _ = kpi.job_margin(n, kpi.settings_with_defaults({"margin_floor_pct": 20}))
    assert margin.value == Decimal("10.0")
    assert margin.severity == "alert" and margin.rows[0]["sheet_margin_pct"] == Decimal("60")
    assert "never used as profit" in " ".join(validate("jobs", m, t.columns).warnings)


def test_thresholds_come_from_settings_not_constants():
    t, m = jobs([["J1", TODAY, "AC", 1, 800, 800, 1000, 120, None]])  # margin 20%, discount 10.7%
    n = normalize(t, "jobs", m)
    strict = kpi.job_margin(n, kpi.settings_with_defaults({"margin_floor_pct": 25, "discount_ceiling_pct": 5}))
    loose = kpi.job_margin(n, kpi.settings_with_defaults({"margin_floor_pct": 15, "discount_ceiling_pct": 15}))
    assert len(strict[0].rows) == 1 and len(strict[1].rows) == 1
    assert len(loose[0].rows) == 0 and len(loose[1].rows) == 0


def test_blank_discount_reported_not_zeroed():
    t, m = jobs([["J1", TODAY, "AC", 1, 800, 800, 1000, None, None], ["J2", TODAY, "AC", 1, 800, 800, 1000, 100, None]])
    _, disc = kpi.job_margin(normalize(t, "jobs", m), kpi.settings_with_defaults({}))
    assert disc.value == Decimal("9.1")  # 100 / 1100 over the one job with a known discount
    assert "1 job has no discount value" in disc.headline
