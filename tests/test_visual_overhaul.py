"""Visual overhaul: the 3D Liquidity Bridge, the semantic palette, the ATW. STUDIO contact dock, no vehicle graphics.

* The bridge is a true waterfall: bank + inflows − commitments equals the forecast's last-day balance, the trough is
  the forecast's lowest day, and the 31–90 day receivables column is shown but never added to the running balance.
* A balance below zero is crimson with a warning halo; a payment due within a week pulses amber.
* Without today's bank balance there is no running total, no trough and no invented date.
* The dock is plain links only (Email, LinkedIn, WhatsApp, ATW. portfolio); a WhatsApp number is never guessed.
"""
from decimal import Decimal
import re
from pathlib import Path

import pytest

from clearview import autoimport, samples
from clearview.desk import build
from clearview.ui import bridge, motion, sculpture, theme, webgl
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
        "#EEF2F6", "#1D4ED8", "#047857", "#6D28D9", "#D97706", "#DC2626")
    cfg = (ROOT / ".streamlit" / "config.toml").read_text()
    assert 'backgroundColor = "#EEF2F6"' in cfg
    for hexcode in ("#1D4ED8", "#047857", "#6D28D9", "#D97706", "#DC2626"):
        assert hexcode in bridge.SCRIPT


def test_no_vehicle_graphics_remain():
    sources = [motion.ENGINE, (ROOT / "masthead.html").read_text(), Path(webgl.__file__).read_text(),
               (ROOT / "clearview" / "ui" / "other_pages.py").read_text(), bridge.SCRIPT]
    for text in sources:
        low = text.lower()
        assert "truck" not in low and "cv-road" not in low and "delivery_run" not in low
    assert not hasattr(webgl, "delivery_run")


def test_dock_links_are_the_atw_studio_contacts_and_never_guess_a_number(monkeypatch):
    monkeypatch.delenv("ATW_WHATSAPP", raising=False)
    cfg = motion.dock_config()
    assert cfg == {"email": "mailto:anjalotwilson@gmail.com",
                   "linkedin": "https://www.linkedin.com/in/anjalo-theophine-wilson/",
                   "whatsapp": "https://api.whatsapp.com/send?text=Hi%20Anjalo%2C%20I%20explored%20ClearView",
                   "portfolio": "https://atwstudio.streamlit.app/",
                   "back": "https://atwstudio.streamlit.app/?work=web"}
    monkeypatch.setenv("ATW_WHATSAPP", "+971 (50) 123-4567")
    assert motion.dock_config()["whatsapp"] == "https://wa.me/971501234567?text=Hi%20Anjalo%2C%20I%20explored%20ClearView"
    monkeypatch.setenv("ATW_WHATSAPP", "12")  # too short to be a number: fall back, never a dead wa.me link
    assert motion.dock_config()["whatsapp"].startswith("https://api.whatsapp.com/send?text=")
    engine = motion.ENGINE
    for cls in ('class="mail"', 'class="li"', 'class="wa"', 'class="atw"', 'class="guide"', 'class="pill"'):
        assert cls in engine
    # The portfolio's own animated figure: its three frames ship with the app and cycle on the portfolio's 7 s keyframes.
    for n in ("look", "whatsapp", "point-up"):
        assert (Path(__file__).resolve().parents[1] / "static" / "atw" / f"contact-{n}.webp").stat().st_size > 1000
    assert "./app/static/atw/contact-${n}.webp" in engine and "['look', 'whatsapp', 'point-up']" in engine
    assert "@keyframes cvContactLook{0%,18%,84%,100%{opacity:1;transform:rotate(-1deg)}23%,79%{opacity:0;transform:rotate(2deg)}}" in engine
    assert "cvContactEmail 7s infinite both" in engine
    assert "fetch(" not in engine and "document.cookie" not in engine and "XMLHttpRequest" not in engine


def test_no_unlaunched_brand_or_address_anywhere():
    """The unlaunched suite name and its address must not appear in anything a visitor can see or a deploy reads."""
    root = Path(__file__).resolve().parents[1]
    banned = ("anlo" + "ris",)
    files = [root / "masthead.html", root / "app.py", root / "README.md"] + sorted((root / "clearview").rglob("*.py"))
    files += sorted((root / ".streamlit").glob("*.toml"))
    for f in files:
        low = f.read_text(encoding="utf-8").lower()
        for word in banned:
            assert word not in low, (f, word)


def test_portfolio_return_pill_sits_in_the_top_bar_and_leaves_the_frame():
    engine = motion.ENGINE
    assert "cv-atw-back" in engine and "back.target = '_top'" in engine
    assert "W.top.location.assign" in engine and "W.open(back.href, '_blank', 'noopener')" in engine
    assert "#cv-atw-back{position:fixed;top:12px" in engine
    assert "\u2190" in engine and "<b>ATW.</b> STUDIO" in engine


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


# ---- 3D cash sculpture: vivid at default view, colour decided in Python ---------------------------

def test_sculpture_day_colours_follow_the_rules():
    c = sculpture.classify
    assert c(-1, 50_000, 10_000, 50_000) == "deficit"            # below zero beats everything
    assert c(5_000, 50_000, 10_000, 50_000) == "below"           # below buffer beats a surge
    assert c(20_000, 50_000, 10_000, 50_000) == "surge"
    assert c(20_000, 1_000, 10_000, 50_000) == "healthy"         # small money-in is not a surge
    assert c(20_000, 0, None, 0) == "healthy"
    assert sculpture.COLORS == {"healthy": "#10B981", "surge": "#38BDF8", "below": "#F59E0B", "deficit": "#EF4444"}
    assert sculpture.CAPS["healthy"] == "#34D399"


def test_sculpture_data_matches_the_forecast():
    desk, _ = clinic_desk(opening=20_000)
    fc = desk.forecast
    d = sculpture.sculpture_data(fc)
    assert [x["balance"] for x in d["days"]] == [float(x.balance) for x in fc.days]
    assert d["days"][d["low"]]["balance"] == float(fc.low.balance)
    for x in d["days"]:
        expect = ("deficit" if x["balance"] < 0 else "below" if x["balance"] < float(fc.buffer) else None)
        if expect:
            assert x["cat"] == expect
    assert any(x["cat"] == "deficit" for x in d["days"])
    if d["peak"] is not None:
        assert d["days"][d["peak"]]["inflow"] == max(x["inflow"] for x in d["days"])
    healthy = sculpture.sculpture_data(clinic_desk(opening=5_000_000)[0].forecast)
    assert {x["cat"] for x in healthy["days"]} <= {"healthy", "surge"}


def test_sculpture_stage_is_dark_vivid_and_self_contained():
    page = sculpture.SCRIPT
    assert "#0B1120" in page and "#131C31" in page                  # midnight-slate studio canvas
    assert "NoToneMapping" in page and "emissive" in page            # colours are not washed out by tone mapping
    for banned in ("fetch(", "XMLHttpRequest", "document.cookie", "http://", "https://", "WebSocket"):
        assert banned not in page
    for word in ("Lowest cash", "Peak inflow", "Buffer floor line", "devicePixelRatio", "OrbitControls"):
        assert word in page
    assert not hasattr(webgl, "cash_sculpture") and "CASH = " not in Path(webgl.__file__).read_text()


def test_dock_sits_above_streamlits_manage_app_button():
    css = motion.ENGINE
    assert "#cv-dock{position:fixed;right:max(20px,env(safe-area-inset-right));bottom:calc(76px + env(safe-area-inset-bottom));z-index:9999;" in css
    assert "cv-has-dock" not in css      # no reserved rail any more: the dock floats in the gutter


def test_masthead_has_no_clipart_or_3d_props():
    page = (ROOT / "masthead.html").read_text()
    assert "#0F172A" in page and "three.module" not in page and "calculator" not in page.lower()


def test_brand_never_uses_the_bi_suffix():
    """The product is "ClearView" only: "BI" must not appear as a word anywhere user-facing."""
    import re
    root = Path(__file__).resolve().parents[1]
    files = [root / "masthead.html", root / "app.py", root / "README.md"]
    files += sorted((root / "clearview").rglob("*.py"))
    for f in files:
        if f.exists():
            assert not re.search(r"\bBI\b", f.read_text(encoding="utf-8")), f


def test_open_tabs_pick_up_a_redeployed_engine():
    """A redeploy does not reload an open tab, so the loader must replace an older engine instead of reusing it:
    otherwise the previous dock (bottom 16px, under "Manage app") stays on screen after a fix ships."""
    from clearview.ui import motion as m
    assert re.fullmatch(r"[0-9a-f]{12}", m.ENGINE_VERSION)
    assert "M.ver === want" in m.LOADER and "M.destroy()" in m.LOADER
    assert "P.location.reload()" in m.LOADER and "sessionStorage" in m.LOADER  # once per version, no loop
    assert "function destroy()" in m.ENGINE and "mo.disconnect()" in m.ENGINE
    assert m.LOADER.count("%s") == 4
