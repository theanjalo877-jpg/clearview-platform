"""One-drop import, the messy-report guardrail and the business-cycle executive verdict.

* Stacked reports: several tables on one sheet are split cleanly (no title overlap), messy headers are tidied,
  and TOTAL / Grand Total lines are never counted on top of the lines they sum.
* Never guess: a summary report without row-level dates produces no dates and no opening balance; the verdict keeps
  Confirmed File Figures apart from Cycle Timing Assumptions driven only by the chosen collection cycle.
* One click: every recognised sheet is applied together; promotion is instant for a sole owner and waits for a second
  person in a team unless the Owner turns Maker-Checker review off (audited).
"""
import logging
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from clearview import autoimport, samples, sandbox, services
from clearview.collections_summary import summary_of as collections_sum
from clearview.db import audit_log
from clearview.desk import build
from clearview.ingest import read_sheet
from clearview.normalize import normalize
from clearview.pnl import summary_of as pnl_sum
from clearview.sections import clean_header, is_total_row, split
from conftest import TODAY, xlsx


APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    logging.disable(logging.WARNING)
    yield lambda: AppTest.from_file(APP, default_timeout=180)
    logging.disable(logging.NOTSET)


def found(data, name):
    return {f.dataset: f for f in autoimport.scan(data, name) if f.ok}


@pytest.fixture(scope="module")
def stacked():
    return autoimport.scan(samples.stacked_report(), samples.STACKED_FILENAME)


# ---- stacked multi-section report ----------------------------------------------------------

def test_stacked_report_is_split_into_three_clean_sections(stacked):
    assert [f.section for f in stacked] == ["1. Specialty Summary", "2. Cash vs Insurance Breakdown",
                                            "3. Monthly P&L (Sep – Nov 2026)"]
    spans = [(f.header_row, f.last_row) for f in stacked]
    assert spans == sorted(spans)
    for (_, end), (start, _) in zip(spans, spans[1:]):
        assert end < start            # no section runs into the next one's title or header
    for f in stacked:                 # each preview names only its own title, once
        assert f.plain.count("“") == 1 and f.section in f.plain
        others = [g.section for g in stacked if g is not f]
        assert not any(o in f.plain for o in others)


def test_messy_headers_are_tidied_for_matching_and_display(stacked):
    by = {f.section[:1]: f for f in stacked}
    assert "Specialty, Patients, Revenue (AED), Direct Cost (AED)" in by["1"].plain
    assert by["2"].mapping["fields"] == {"channel": "Payer Type", "billed": "Billed Amount (AED)",
                                         "collected": "Collected (AED)", "pending": "Pending (AED)"}
    assert by["3"].mapping["fields"] == {"line": "Particulars", "amount": "Amount (AED)"}
    assert clean_header("  Insurence   Amt (AED) :") == "Insurance Amount (AED)"
    assert clean_header("Pendng\nAmnt") == "Pending Amount"


def test_total_rows_are_never_double_counted(stacked):
    by = {f.dataset: f for f in stacked if f.ok}
    coll = collections_sum(by["collections"].result.records)
    assert coll["pending"] == Decimal(samples.INSURANCE) == Decimal(749_267)     # not 1,498,534
    assert coll["collected"] == Decimal(samples.CASH_INCOME)
    assert coll["billed"] == Decimal(samples.REVENUE)                            # not 1,861,476
    assert len(by["collections"].result.records) == 2
    totals = [e for e in by["collections"].result.excluded if "total line" in e.reasons[0]]
    assert [e.row for e in totals] == [18]
    pnl = pnl_sum(by["pnl"].result.records)
    assert pnl["income"] == Decimal(930_738) and pnl["net"] == Decimal(samples.NET_PROFIT) == Decimal(191_890)
    assert pnl["cost"] + pnl["expense"] == Decimal(738_848)
    assert not by["pnl"].result.warnings and not by["collections"].result.warnings   # stated totals agree with the lines
    specialty = next(f for f in stacked if f.section.startswith("1."))
    # A names-and-numbers table is now shown in its own words, but never added to profit or cash.
    assert specialty.dataset == "breakdowns"
    line = autoimport.describe(specialty)
    assert "930,738" in line and "1,861,476" not in line and "matches the file's own total" in line
    assert "nothing is counted twice" in line
    assert pnl["income"] == Decimal(930_738)     # the P&L income is unchanged by the breakdown


def test_total_rows_are_skipped_in_every_dataset_but_real_names_are_kept():
    rows = [["Customer", "Invoice", "Due", "Amount (AED)"],
            ["Total Gas LLC", "INV-1", "05/12/2026", 1000],
            ["Desert Line", "INV-2", "20/12/2026", 2500],
            ["Grand Total", None, None, 3500]]
    data = xlsx({"Receivables": rows})
    f = found(data, "r.xlsx")["receivables"]
    assert {r.values["party"] for r in f.result.records} == {"Total Gas LLC", "Desert Line"}
    assert sum(r.values["open_amount"] for r in f.result.records) == Decimal(3500)
    assert [e.row for e in f.result.excluded if e.kind == "rule"] == [4]
    assert is_total_row(["Sub-total", 12]) and is_total_row(["  TOTAL  ", 5]) and is_total_row(["Total insurance", 9])
    assert not is_total_row(["Total Gas LLC", "INV-1", 1000])


def test_repeated_header_on_a_long_sheet_is_not_read_as_data():
    rows = [("Customer", "Invoice", "Due", "Amount"), ("A", "1", "01/12/2026", 10), (),
            ("Customer", "Invoice", "Due", "Amount"), ("B", "2", "02/12/2026", 20)]
    parts = split("S", rows)
    assert len(parts) == 1 and parts[0].repeated_headers == [4] and len(parts[0].rows) == 2


# ---- never guess or fabricate ---------------------------------------------------------------

def stacked_desk(stacked, cycle="healthcare", opening=None):
    ds = {f.dataset: f.result for f in stacked if f.ok}
    settings = {"min_cash_buffer": samples.BUFFER}
    if cycle:
        settings["collection_cycle"] = cycle
    return build(ds, settings, opening, TODAY)


def test_summary_report_never_invents_dates_or_an_opening_balance(stacked):
    for f in stacked:
        if f.ok:
            for r in f.result.records:
                assert not any(hasattr(v, "isoformat") for v in r.values.values()), r.values
    desk = stacked_desk(stacked)
    assert desk.forecast is None and desk.opening is None          # no bank balance → no forecast, none assumed
    v = desk.verdict
    bank = next(i for i in v.inputs if i["label"] == "Today's bank balance")
    assert bank["value"] is None and "never assumes" in bank["source"]
    desk = stacked_desk(stacked, opening=Decimal(500_000))
    assert desk.forecast is None   # still nothing dated to project: the pending claims get no invented dates
    assert any("forecast has nothing to project" in g for g in desk.gaps)


def test_confirmed_figures_are_separate_from_cycle_timing_assumptions(stacked):
    v = stacked_desk(stacked).verdict
    confirmed = {i["label"]: i["value"] for i in v.confirmed}
    assert confirmed == {"Revenue (income lines)": Decimal(930_738),
                         "Operating Expenses (cost of sales + overheads)": Decimal(738_848),
                         "Net Operating Profit": Decimal(191_890),
                         "Cash Collected": Decimal(181_471),
                         "Insurance Claims Pending": Decimal(749_267)}
    labels = [a["label"] for a in v.assumptions]
    assert labels[0] == "60–90 Day Insurance Payout"
    assert "gives no settlement dates" in v.assumptions[0]["text"] and "Healthcare / Insurance Claims" in v.assumptions[0]["text"]
    assert not v.awaiting_dated
    # nothing appears in both groups
    assert not set(confirmed) & set(labels)
    # a different cycle changes only the timing assumption, never a confirmed figure
    b2b = stacked_desk(stacked, cycle="b2b").verdict
    assert {i["label"]: i["value"] for i in b2b.confirmed} == confirmed
    assert b2b.assumptions[0]["label"] == "30–60 Day Customer Payment"
    none = stacked_desk(stacked, cycle=None).verdict
    assert none.assumptions[0]["label"] == "Settlement timing unknown"
    assert "will not guess" in none.assumptions[0]["text"]
    assert v.summary == ("Operating Profit: +AED 191,890 (Healthy) · Cash Timing Note: AED 749,267 is awaiting 90-day "
                         "insurance settlement — maintain AED 475,000 buffer for upcoming payroll")


def test_dated_receivables_are_confirmed_not_assumed():
    ds = {k: f.result for k, f in found(samples.workbook(TODAY), samples.FILENAME).items()}
    v = build(ds, {"min_cash_buffer": samples.BUFFER, "collection_cycle": "healthcare", "horizon_days": 90},
              Decimal(samples.OPENING_BALANCE), TODAY).verdict
    assert v.awaiting_dated and not any("Payout" in a["label"] for a in v.assumptions)
    assert any(i["label"].startswith("Open claims") and i["value"] == Decimal(749_267) for i in v.confirmed)


# ---- one-click multi-sheet auto-import ------------------------------------------------------

def test_clinic_workbook_every_sheet_recognised_in_one_pass():
    got = found(samples.workbook(TODAY), samples.FILENAME)
    assert {k: (f.sheet, len(f.result.records)) for k, f in got.items()} == {
        "pnl": ("P&L Sep-Nov", 16), "receivables": ("Insurance Claims", 36),
        "payables": ("Supplier Bills", 5), "cash_plan": ("Payroll & Rent", 23)}
    assert got["pnl"].mapping["fields"] == {"line": "Account Name", "amount": "Period (AED)"}   # not Year-to-Date
    assert got["pnl"].mapping["period_days"] == 91
    assert sum(r.values["open_amount"] for r in got["receivables"].result.records) == Decimal(749_267)


def test_sandbox_workbook_auto_import_matches_the_hand_confirmed_mapping():
    data = sandbox.workbook(TODAY)
    got = found(data, sandbox.FILENAME)
    for key in ("receivables", "payables", "cash_plan", "jobs"):
        sheet, mapping = sandbox.mapping(key)
        hand = normalize(read_sheet(data, sandbox.FILENAME, sheet), key, mapping)
        assert got[key].sheet == sheet
        assert (len(got[key].result.records), len(got[key].result.excluded)) == (len(hand.records), len(hand.excluded)), key


def owner(conn, email="solo@example.com"):
    uid = services.create_user(conn, email, "Solo Owner", "a-long-enough-pass")
    wid = services.create_workspace(conn, "Al Noor Clinic", uid)
    return wid, services.user(conn, uid)


def test_apply_to_decision_desk_promotes_instantly_for_a_sole_owner(conn):
    wid, me = owner(conn)
    data = samples.workbook(TODAY)
    out = services.apply_import(conn, wid, me, data, samples.FILENAME, list(found(data, samples.FILENAME).values()))
    assert {o["dataset"]: o["status"] for o in out} == {"pnl": "verified", "receivables": "verified",
                                                         "payables": "verified", "cash_plan": "verified"}
    loaded, meta = services.load_data(conn, wid)
    assert loaded["pnl"] is not None and all(m["status"] == "verified" for m in meta.values())
    services.update_settings(conn, wid, me, {"collection_cycle": "healthcare", "min_cash_buffer": samples.BUFFER})
    ws = services.workspace(conn, wid)
    assert ws["settings_json"]["horizon_days"] == 90          # the 60–90 day cycle extends the forecast window
    desk = build(loaded, ws["settings_json"], Decimal(samples.OPENING_BALANCE), TODAY)
    assert desk.forecast.horizon == 90 and desk.verdict.tone == "timing"
    assert desk.verdict.profit == Decimal(191_890) and desk.verdict.insurance_share == Decimal("80.5")
    assert desk.verdict.below_buffer and desk.verdict.recovers_on is not None
    actions = [r.action for r in conn.execute(select(audit_log.c.action).where(audit_log.c.workspace_id == wid))]
    assert actions.count("upload.mapped") == 4 and actions.count("upload.verified") == 4


def test_apply_waits_for_review_in_a_team_until_the_owner_turns_it_off(conn):
    wid, people = services.create_sandbox(conn, TODAY)
    me = people["owner"]
    data = samples.stacked_report()
    usable = [f for f in autoimport.scan(data, samples.STACKED_FILENAME) if f.ok]
    out = services.apply_import(conn, wid, me, data, samples.STACKED_FILENAME, usable)
    assert {o["status"] for o in out} == {"pending"}                     # maker-checker is on in a team
    with pytest.raises(services.Denied):
        services.verify_batch(conn, wid, me, out[0]["batch"])
    with pytest.raises(services.Denied):                                 # only an Owner may switch review off
        services.update_settings(conn, wid, people["accountant"], {"maker_checker": False})
    services.update_settings(conn, wid, me, {"maker_checker": False})
    for o in out:
        services.verify_batch(conn, wid, me, o["batch"])
    loaded, _ = services.load_data(conn, wid)
    assert loaded["collections"] is not None and loaded["pnl"] is not None
    detail = [r.detail_json for r in conn.execute(select(audit_log).where(
        audit_log.c.workspace_id == wid, audit_log.c.action == "upload.verified")).fetchall()][-1]
    assert detail.get("self_verified_review_off") is True
    services.update_settings(conn, wid, me, {"maker_checker": True})    # and back on
    assert services.workspace(conn, wid)["settings_json"]["maker_checker"] is True


def test_apply_refuses_a_file_with_nothing_recognised(conn):
    wid, me = owner(conn)
    with pytest.raises(ValueError):
        services.apply_import(conn, wid, me, b"x", "x.xlsx", [])


def test_collection_cycle_is_validated(conn):
    wid, me = owner(conn)
    with pytest.raises(ValueError):
        services.update_settings(conn, wid, me, {"collection_cycle": "lottery"})
    services.update_settings(conn, wid, me, {"collection_cycle": "b2b"})
    assert services.workspace(conn, wid)["settings_json"]["horizon_days"] == 60


# ---- the screens -----------------------------------------------------------------------------

def test_landing_is_calm_one_primary_action_and_three_steps(app):
    at = app().run()
    assert not at.exception
    assert at.button[0].label == "Open Live Demo (1 Click)"
    assert [e.label for e in at.expander][:1] == ["Client Sign In / Create Account"]
    html = " ".join(m.value for m in at.markdown)
    for step in ("Step 1: Drop Your Excel", "Step 2: Set Cash &amp; Payment Cycle", "Step 3: Executive Decision Desk"):
        assert step in html


def test_desk_shows_verdict_step_two_and_mind_map(app):
    at = app().run()
    at.button[0].click().run()
    assert not at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "Executive verdict" in html and "Confirmed file figures" in html and "Cycle timing assumptions" in html
    assert any(e.label.startswith("Step 2 · Set Cash & Payment Cycle") for e in at.expander)
    assert any(s.label == "Industry & Collection Cycle" for s in at.selectbox)
    assert any(n.label.startswith("Safety buffer floor") for n in at.number_input)
    at.session_state["page"] = "Data & Mapping"
    at.run()
    assert not at.exception
    assert any(e.label == "Advanced Manual Column Mapper" for e in at.expander)
    assert any(b.label == "Sample stacked management report" for b in at.get("download_button"))
