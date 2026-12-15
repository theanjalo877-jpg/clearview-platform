"""Layouts accountants really send, rebuilt with made-up names and numbers (never a client's file).

* a T-account P&L: expenses on the left, income on the right, totals with no label, a month in the title;
* an income report with the department written once and carried down, "-" for nothing, a total line;
* a statistics sheet with counts and averages beside money, and a copy of it sorted differently;
* the same table arriving again in a second file;
* a retail sales sheet with no insurance at all.
"""
from decimal import Decimal

from conftest import TODAY, xlsx

from clearview import autoimport, breakdown, layout, services
from clearview.desk import build
from clearview.pnl import summary_of as pnl_sum
from clearview.ui.breakdowns import summary

PNL = [
    ["Palm Clinic P&L A/c- MAR 2026", None, None, None, None],
    ["Expences", None, "Amount", "Income", "Amount"],
    ["GENERAL EXPENCES", None, None, "GENERAL INCOME", None],
    [" SALARIES", None, 120000, "PHYSIOTHERAPY", 150000],
    [" RENT", None, 20000, "DENTAL", 60000],
    [" UTILITIES", None, 5000, "PHARMACY", 15000],
    [" DEPRECIATION", None, 8000, None, 225000],          # the income total, written with no label
    [" MARKETING", None, 7000, None, None],
    [None, None, 160000, None, None],                      # the expense total, no label either
    ["Net Profit", None, 65000, None, None],
    [None, None, None, None, None],
    [None, None, 160000, None, 225000],                    # both totals repeated at the foot
]
INCOME = [
    ["Palm Clinic Income Report MAR 2026", None, None, None, None],
    ["Department", "Doctor's Name", "Payment", "Insurance", "Total"],
    ["Physio", "Dr Alpha", 10000, 90000, 100000],
    [None, "Dr Beta", 5000, 45000, 50000],                 # department carried down from the row above
    ["Dental", "Dr Gamma", 20000, 40000, 60000],
    ["Pharmacy", "Counter", 15000, "-", 15000],            # "-" means nothing billed to insurers
    ["Total", None, 50000, 175000, 225000],
]
STATS = [
    ["Clinician", "Specialty", "Total No. of working days", "Total No. of services", "Average revenue/ day",
     "Insurance claimed amount"],
    ["Dr Alpha", "Physio", 20, 300, 4500, 90000],
    ["Dr Beta", "Physio", 15, 200, 3000, 45000],
    ["Dr Gamma", "Dental", 18, 90, 2222.22, 40000],
    [None, None, 53, 590, None, 175000],
]
RANK = [["Clinician", "Specialty", "Insurance claimed amount"],
        ["Dr Alpha", "Physio", 90000], ["Dr Beta", "Physio", 45000], ["Dr Gamma", "Dental", 40000]]


def scan(sheets, name="palm.xlsx"):
    return autoimport.scan(xlsx(sheets), name)


def by_sheet(found):
    return {f.where.split(" › ")[0].strip(): f for f in found}


def test_month_in_the_title_gives_the_period():
    assert layout.month_period(["Palm Clinic P&L A/c- MAR 2026"]) == ("March 2026", 31)
    assert layout.month_period(["Report NOV- 2026"]) == ("November 2026", 30)
    assert layout.month_period(["No month here"]) is None


def test_t_account_pnl_is_unfolded_and_unlabelled_totals_are_never_counted():
    found = scan({"MAR 2026": PNL})
    pnl = next(f for f in found if f.dataset == "pnl")
    s = pnl_sum(pnl.result.records)
    assert s["income"] == Decimal(225000)                  # "GENERAL INCOME" is income, not an expense heading
    assert s["cost"] + s["expense"] == Decimal(160000)     # the label-less 160,000 and 225,000 are not added again
    assert s["net"] == Decimal(65000)                      # equals the file's own Net Profit line
    assert {r.values["line"].strip() for r in pnl.result.records if r.values["section"] == "income"} == \
        {"PHYSIOTHERAPY", "DENTAL", "PHARMACY"}            # income labels keep their own amounts
    assert pnl.result.mapping["period_days"] == 31
    assert not pnl.result.warnings
    reasons = " ".join("; ".join(e.reasons) for e in pnl.result.excluded)
    assert "total" in reasons.lower()


def test_income_report_is_read_in_its_own_words_and_checked_against_its_total():
    found = scan({"Income": INCOME})
    f = next(f for f in found if f.dataset == "breakdowns")
    meta, recs = breakdown.tables(f.result)[0]
    assert meta["title"] == "Palm Clinic Income Report MAR 2026"
    assert meta["item"] == "Doctor's Name" and meta["group"] == "Department"
    assert [m["name"] for m in meta["measures"]] == ["Payment", "Insurance", "Total"]   # no invented columns
    assert {r.values["group"] for r in recs} == {"Physio", "Dental", "Pharmacy"}
    beta = next(r for r in recs if r.values["label"] == "Dr Beta")
    assert beta.values["group"] == "Physio" and any("carried down" in a for a in beta.assumptions)
    counter = next(r for r in recs if r.values["label"] == "Counter")
    assert Decimal(str(counter.values["m:Insurance"])) == 0          # "-" read as nothing, and said so
    assert all(c["ok"] for c in meta["checks"]) and {c["measure"] for c in meta["checks"]} == {"Payment", "Insurance", "Total"}
    assert len(recs) == 4                                            # the Total line is a check, not a line
    s = summary(meta, recs)
    assert s["totals"]["Total"] == Decimal(225000)
    assert s["ranked"][0] == ("Physio", Decimal(150000))
    assert "Physio" in s["headline"] and "67%" in s["headline"]
    line = autoimport.describe(f)
    assert "225,000" in line and "nothing is counted twice" in line


def test_counts_and_averages_are_never_added_as_money_and_a_resorted_copy_is_shown_once():
    found = by_sheet(scan({"Stats": STATS, "RANK": RANK}))
    stats, rank = found["Stats"], found["RANK"]
    meta, recs = breakdown.tables(stats.result)[0]
    kinds = {m["name"]: m["kind"] for m in meta["measures"]}
    assert kinds["Total No. of working days"] == "count" and kinds["Total No. of services"] == "count"
    assert kinds["Average revenue/ day"] == "ratio" and kinds["Insurance claimed amount"] == "money"
    assert "Average revenue/ day" not in meta["sums"]                # an average is never summed
    assert meta["main"] == "Insurance claimed amount"
    assert [c["measure"] for c in meta["checks"]] == ["Insurance claimed amount"] and meta["checks"][0]["ok"]
    assert not rank.ok and "shown once" in rank.reason


def test_a_breakdown_that_only_repeats_the_pnl_lines_is_not_shown_twice():
    same = [["Specialty", "Income"], ["PHYSIOTHERAPY", 150000], ["DENTAL", 60000], ["PHARMACY", 15000],
            ["Total", 225000]]
    found = by_sheet(scan({"MAR 2026": PNL, "Summary": same}))
    assert found["MAR 2026"].dataset == "pnl"
    assert not found["Summary"].ok and "P&L" in found["Summary"].reason


def test_insurance_share_and_the_monthly_cash_gap_come_from_the_files_only():
    found = scan({"MAR 2026": PNL, "Income": INCOME})
    ds = {f.dataset: f.result for f in found if f.ok}
    assert set(ds) == {"pnl", "breakdowns"}
    desk = build(ds, {"collection_cycle": "healthcare"}, None, TODAY)
    v = desk.verdict
    assert v.profit == Decimal(65000)
    assert v.insurance_share == Decimal("77.8")                      # 175,000 of 225,000, from the Insurance column
    assert "Insurance" in (v.mix_source or "")
    assert v.cash_out_month == Decimal(152000)                       # 160,000 costs less 8,000 depreciation
    assert v.cash_gap_month == Decimal(102000)                       # 152,000 less the 50,000 paid at the time
    assert any("Enter today's bank balance" in line for line in v.lines)   # no balance is ever assumed


def test_retail_sales_by_branch_needs_no_insurance_and_shows_no_claims_gap():
    pnl = [["Corner Market P&L A/c- MAR 2026", None, None, None, None],
           ["Expenses", None, "Amount", "Income", "Amount"],
           [" SALARIES", None, 30000, "SALES", 90000],
           [" RENT", None, 10000, None, 90000],
           [None, None, 40000, None, None],
           ["Net Profit", None, 50000, None, None]]
    branches = [["Branch", "Region", "Sales (AED)", "Returns (AED)"],
                ["Marina", "Dubai", 50000, 1000], ["Khalidiya", "Abu Dhabi", 40000, 500],
                ["Grand Total", None, 90000, 1500]]
    found = scan({"MAR 2026": pnl, "Branches": branches}, "market.xlsx")
    ds = {f.dataset: f.result for f in found if f.ok}
    meta, recs = breakdown.tables(ds["breakdowns"])[0]
    assert meta["item"] == "Branch" and all(c["ok"] for c in meta["checks"])
    v = build(ds, {"collection_cycle": "retail"}, None, TODAY).verdict
    assert v.profit == Decimal(50000) and v.cash_out_month == Decimal(40000)
    assert v.cash_gap_month is None and not v.insurance_share       # all sales are paid at the till


def test_the_same_table_in_a_second_file_is_stored_once(conn):
    uid = services.create_user(conn, "owner@example.com", "Owner", "a-long-enough-pass")
    wid = services.create_workspace(conn, "Palm Clinic", uid)
    me = services.user(conn, uid)
    one = xlsx({"MAR 2026": PNL, "Income": INCOME})
    two = xlsx({"Income Sheet": INCOME, "Stats": STATS})
    first = services.apply_import(conn, wid, me, one, "pnl.xlsx", [f for f in autoimport.scan(one, "pnl.xlsx") if f.ok])
    assert {o["dataset"] for o in first} == {"pnl", "breakdowns"}
    second = services.apply_import(conn, wid, me, two, "rev.xlsx", [f for f in autoimport.scan(two, "rev.xlsx") if f.ok])
    bd = next(o for o in second if o["dataset"] == "breakdowns")
    assert any("Income Sheet" in s for s in bd["skipped"])
    loaded, _ = services.load_data(conn, wid)
    titles = [m["title"] for m, _ in breakdown.tables(loaded["breakdowns"])]
    assert len(titles) == 2 and titles.count("Palm Clinic Income Report MAR 2026") == 1
    assert pnl_sum(loaded["pnl"].records)["income"] == Decimal(225000)   # tables never change the P&L
    try:
        services.apply_import(conn, wid, me, one, "pnl-copy.xlsx",
                              [f for f in autoimport.scan(one, "pnl-copy.xlsx") if f.ok and f.dataset == "breakdowns"])
        raise AssertionError("a file with nothing new must say so")
    except ValueError as exc:
        assert "already on the Decision Desk" in str(exc)
