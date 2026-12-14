"""Visual overhaul: the 3D Liquidity Bridge, the semantic palette, the ANLORIS concierge dock, no vehicle graphics.

* The bridge is a true waterfall: bank + inflows − commitments equals the forecast's last-day balance, the trough is
  the forecast's lowest day, and the 31–90 day receivables column is shown but never added to the running balance.
* A balance below zero is crimson with a warning halo; a payment due within a week pulses amber.
* Without today's bank balance there is no running total, no trough and no invented date.
* The dock is plain links only; the WhatsApp number and portfolio URL come from settings and are never guessed.
"""
from decimal import Decimal
from pathlib import Path

import pytest

from clearview import autoimport, samples
from clearview.desk import build
from clearview.ui import bridge, motion, theme, webgl
from conftest import TODAY

ROOT = Path(__file__).resolve().parents[1]


def clinic_desk(opening=samples.OPENING_BALANCE, horizon=30):
    got = {f.dataset: f.result for f in autoimport.scan(samples.workbook(TODAY), samples.FILENAME) if f.ok}
    settings = {"min_cash_buffer": samples.BUFFER, "collection_cycle": "healthcare", "horizon_days": horizon}
    return build(got, settings, None if opening is None else Decimal(opening), TODAY), got


def by_id(d):
    return {c["id"]: c for c in d["columns"]}


def test_bridge_reconciles_to_the_forecast():
    desk, data = clinic_desk()
    fc = desk.forecast
    d = bridge.bridge_data(desk, data)
    cols = by_id(d)
    assert [c["id"] for c in d["columns"]] == ["bank", "in", "rec", "out", "trough"]
    assert d["reconciles"] is True and d["waterfall"]
    bank, inflow, out = cols["bank"], cols["in"], cols["out"]
    assert bank["value"] == float(fc.opening) and bank["kind"] == "input" and bank["color"] == "cobalt"
    assert inflow["value"] == float(sum(e.amount for e in fc.events if e.amount > 0)) and inflow["color"] == "emerald"
    assert out["value"] == float(sum(e.amount for e in fc.events if e.amount < 0)) and out["color"] == "amber"
    # each step starts where the last one ended; the bridge lands on the forecast's closing balance
    assert inflow["base"] == bank["top"] and out["base"] == inflow["top"]
    assert out["top"] == float(fc.end.balance) == bank["value"] + inflow["value"] + out["value"]
    assert cols["trough"]["top"] == float(fc.low.balance) and cols["trough"]["end"] == float(fc.end.balance)
    assert [p["b"] for p in d["days"]] == [float(x.balance) for x in fc.days]


def test_receivables_after_the_window_are_shown_but_never_added():
    desk, data = clinic_desk()
    rec = by_id(bridge.bridge_data(desk, data))["rec"]
    expected = sum(r.values["open_amount"] for r in data["receivables"].records
                   if 30 <= (r.values["due_date"] - TODAY).days <= 90)
    assert expected > 0 and rec["value"] == float(expected)
    assert rec["step"] == "aside" and rec["base"] == 0 and rec["color"] == "violet" and rec["kind"] == "confirmed"
    assert "Not counted" in rec["detail"]


def test_negative_trough_is_crimson_with_a_halo_and_imminent_bills_pulse():
    desk, data = clinic_desk(opening=20_000)
    fc = desk.forecast
    assert fc.low.balance < 0
    cols = by_id(bridge.bridge_data(desk, data))
    t = cols["trough"]
    assert t["color"] == "crimson" and t["halo"] and t["text"].startswith("−AED")
    soon = any(e.amount < 0 and (e.day - TODAY).days < bridge.IMMINENT_DAYS for e in fc.events)
    assert cols["out"]["pulse"] is soon
    # a healthy balance is not painted as a deficit
    calm = by_id(bridge.bridge_data(*clinic_desk(opening=5_000_000)))["trough"]
    assert calm["color"] == "cobalt" and not calm["halo"]


def test_no_bank_balance_means_no_running_total_and_no_invented_dates():
    stacked = autoimport.scan(samples.stacked_report(), samples.STACKED_FILENAME)
    ds = {f.dataset: f.result for f in stacked if f.ok}
    desk = build(ds, {"min_cash_buffer": samples.BUFFER, "collection_cycle": "healthcare"}, None, TODAY)
    d = bridge.bridge_data(desk, ds)
    ids = [c["id"] for c in d["columns"]]
    assert "bank" not in ids and "trough" not in ids
    assert d["days"] == [] and d["waterfall"] is False and d["reconciles"] is None
    assert "never assumes" in d["note"]
    rec = by_id(d)["rec"]
    assert rec["kind"] == "assumption" and rec["value"] == 749_267.0     # pending amount confirmed, timing assumed
    assert by_id(d)["in"]["value"] == float(samples.CASH_INCOME)
    # a typed bank balance is shown as your input, but still nothing is projected without dated rows
    desk = build(ds, {"min_cash_buffer": samples.BUFFER, "collection_cycle": "healthcare"}, Decimal(520_000), TODAY)
    d = bridge.bridge_data(desk, ds)
    assert by_id(d)["bank"]["kind"] == "input" and by_id(d)["bank"]["value"] == 520_000.0
    assert "trough" not in by_id(d) and d["days"] == [] and "never invents dates" in d["note"]


def test_bridge_page_is_self_contained():
    page = bridge.SCRIPT
    for banned in ("fetch(", "XMLHttpRequest", "document.cookie", "http://", "https://", "WebSocket"):
        assert banned not in page
    assert "./app/static/three/three.module.min.js" in page
    assert "devicePixelRatio" in page and "ShaderMaterial" in page and "OrbitControls" in page


def test_semantic_palette():
    assert (theme.ALABASTER, theme.COBALT, theme.EMERALD, theme.VIOLET, theme.AMBER, theme.CRIMSON) == (
        "#F6F7F9", "#1D4ED8", "#047857", "#6D28D9", "#D97706", "#DC2626")
    cfg = (ROOT / ".streamlit" / "config.toml").read_text()
    assert 'backgroundColor = "#F6F7F9"' in cfg
    for hexcode in ("#1D4ED8", "#047857", "#6D28D9", "#D97706", "#DC2626"):
        assert hexcode in bridge.SCRIPT


def test_no_vehicle_graphics_remain():
    sources = [motion.ENGINE, (ROOT / "masthead.html").read_text(), Path(webgl.__file__).read_text(),
               (ROOT / "clearview" / "ui" / "other_pages.py").read_text(), bridge.SCRIPT]
    for text in sources:
        low = text.lower()
        assert "truck" not in low and "cv-road" not in low and "delivery_run" not in low
    assert not hasattr(webgl, "delivery_run")


def test_dock_links_come_from_settings_and_are_never_guessed(monkeypatch):
    for k in ("ANLORIS_WHATSAPP", "ANLORIS_PORTFOLIO_URL", "ANLORIS_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    cfg = motion.dock_config()
    assert cfg == {"whatsapp": "", "email": "anjalo@anloris.ae", "portfolio": ""}
    monkeypatch.setenv("ANLORIS_WHATSAPP", "+971 (50) 000-0000")
    monkeypatch.setenv("ANLORIS_PORTFOLIO_URL", "http://not-https.example")
    cfg = motion.dock_config()
    assert cfg["whatsapp"] == "971500000000" and cfg["portfolio"] == ""
    monkeypatch.setenv("ANLORIS_PORTFOLIO_URL", "https://portfolio.example")
    assert motion.dock_config()["portfolio"] == "https://portfolio.example"
    engine = motion.ENGINE
    assert "cv-anloris" in engine and "https://wa.me/" in engine and "mailto:" in engine
    assert "fetch(" not in engine and "document.cookie" not in engine and "XMLHttpRequest" not in engine


def test_ambient_tint_is_stable_and_calm():
    a, b = motion.tint_for("7:1"), motion.tint_for("7:2")
    assert a == motion.tint_for("7:1") and a != b
    assert motion.tint_for("") == "29,78,216"
    for seed in ("1:0", "2:5", "abc", "99:12"):
        r, g, bl = map(int, motion.tint_for(seed).split(","))
        assert bl > r and bl > g          # stays in the cobalt–indigo family, never a semantic warning colour


@pytest.mark.parametrize("opening", [None, 0])
def test_bridge_handles_edge_balances(opening):
    desk, data = clinic_desk(opening=opening)
    d = bridge.bridge_data(desk, data)
    if opening is None:
        assert d["waterfall"] is False
    else:
        assert d["reconciles"] is True and by_id(d)["bank"]["top"] == 0.0


def test_no_gridlines_anywhere():
    assert "GridHelper" not in bridge.SCRIPT
    assert "#cv-depth .grid" not in motion.ENGINE and 'class="grid"' not in motion.ENGINE
    from clearview.ui import visuals
    assert visuals.AXIS["showgrid"] is False
    assert "gridcolor" not in Path(visuals.__file__).read_text()
