"""3D Architectural Liquidity Bridge & Trajectory Stage (Three.js r170, vendored under static/three: no network).

A waterfall of wide glass-and-matte columns on a clean, gridless floor:
    Bank cash today → 0–30 day inflows → 31–90 day insurance / credit → bills · loan · payroll → net forecast trough
with the daily forecast balance drawn behind it as a spline ribbon.

Every figure is computed here, in Python, from the same desk, forecast and verdict as the cards; the browser only
draws them. The waterfall reconciles exactly: bank + inflows − commitments = the forecast's last-day balance. The
31–90 day column is outside the forecast window, so it stands on its own and is never added to the running balance.
Each column says whether it is your input, a confirmed file figure, or a cycle-timing assumption (dashed edges).

The frame is a static srcdoc iframe: it never calls the server, sets no cookies, and every user action stays on
Streamlit's Python session channel.
"""
from __future__ import annotations

import json
from decimal import Decimal

import streamlit.components.v1 as components

from ..verdict import aed

ZERO = Decimal(0)
IMMINENT_DAYS = 7   # an outgoing payment due within this many days pulses amber


def _f(v) -> float | None:
    return None if v is None else float(v)


def _top(events, n: int = 5) -> list[dict]:
    rows = sorted(events, key=lambda e: -abs(e.amount))[:n]
    return [{"label": e.label, "day": e.day.strftime("%d %b"), "amount": float(abs(e.amount))} for e in rows]


def bridge_data(desk, data: dict, scenario=None) -> dict:
    """Plain numbers for the stage (JSON). Never invents a date or a balance: without today's bank balance there
    is no running total and no trough, only the confirmed figures standing on their own."""
    v = desk.verdict
    fc = desk.forecast
    cur = desk.settings["base_currency"]
    as_of = desk.as_of
    cols: list[dict] = []

    def col(key, label, title, value, color, kind, base, top, step, detail, source="", sub="", **extra):
        cols.append({"id": key, "label": label, "title": title, "value": _f(value), "text": aed(value, cur, sign=step == "delta"),
                     "color": color, "kind": kind, "base": _f(base), "top": _f(top), "step": step, "detail": detail,
                     "source": source, "sub": sub, **extra})

    # ---- 31–90 day receivables (outside any 30-day window: shown, never added)
    horizon = fc.horizon if fc is not None else 30
    rec = data.get("receivables")
    later = ZERO
    if rec is not None:
        later = sum((r.values["open_amount"] for r in rec.records if r.currency == cur
                     and horizon <= (r.values["due_date"] - as_of).days <= 90), ZERO)

    def receivables_column():
        if later > 0:
            col("rec", f"Insurance & Credit · {horizon + 1}–90 days", "Delayed receivables", later, "violet", "confirmed",
                0, later, "aside", "Open insurance claims and customer invoices due after the forecast window, by the "
                "due dates written in your file. Not counted in the forecast balance.", rec.source(),
                sub=f"Due days {horizon + 1}–90 · not in forecast")
        elif rec is None and v is not None and v.awaiting:
            window = v.cycle_label.split("·")[-1].strip() if v.cycle_label else ""
            col("rec", "Insurance & Credit Pipeline", "Delayed receivables", v.awaiting, "violet", "assumption", 0, v.awaiting,
                "aside", ("The pending amount is a confirmed file figure; its arrival "
                          + (f"within the {window} window " if window else "")
                          + "is a cycle-timing assumption. Not counted in the forecast balance."),
                v.awaiting_source, sub="Assumed timing · not in forecast")

    if fc is not None:
        inflow = sum((e.amount for e in fc.events if e.amount > 0), ZERO)
        outflow = -sum((e.amount for e in fc.events if e.amount < 0), ZERO)
        bank = fc.opening
        after_in = bank + inflow
        end = fc.end.balance
        low = fc.low
        soon = [e for e in fc.events if e.amount < 0 and (e.day - as_of).days < IMMINENT_DAYS]
        col("bank", "Bank Cash Today", "Bank balance", bank, "cobalt", "input", 0, bank, "total",
            "Today's bank balance as you entered it. ClearView never assumes one.", "Entered by you",
            sub=f"Entered for {as_of:%d %b}")
        col("in", f"Inflows · 0–{horizon} days", "Confirmed inflows", inflow, "emerald", "confirmed", bank, after_in, "delta",
            "Dated money-in rows inside the forecast window (customer invoices on their due date, planned deposits).",
            "Receivables & cash plan", sub=f"{sum(1 for e in fc.events if e.amount > 0)} dated receipts",
            items=_top([e for e in fc.events if e.amount > 0]))
        receivables_column()
        col("out", "Bills · Loan · Payroll", "Upcoming commitments", -outflow, "amber", "confirmed", after_in, end, "delta",
            "Dated money-out rows inside the forecast window: supplier bills, loan instalments, payroll and rent.",
            "Payables & cash plan",
            sub=(f"{len(soon)} due within {IMMINENT_DAYS} days" if soon else f"{sum(1 for e in fc.events if e.amount < 0)} dated payments"),
            pulse=bool(soon), items=_top([e for e in fc.events if e.amount < 0]))
        below = fc.buffer is not None and low.balance < fc.buffer
        col("trough", "Net Forecast Trough", "Lowest balance", low.balance, "crimson" if low.balance < 0 else "cobalt",
            "confirmed", 0, low.balance, "total",
            (f"The lowest daily balance in the {horizon}-day forecast, on {low.day:%a %d %b}. "
             f"Day-{horizon} closing balance: {aed(end, cur)}."
             + (f" Below your safety buffer of {aed(fc.buffer, cur)}." if below else "")),
            "Forecast", sub=f"{low.day:%a %d %b} · day {horizon} closes {aed(end, cur)}",
            halo=bool(low.balance < 0), end=_f(end), endText=aed(end, cur), below_buffer=below)
        days = [{"d": d.day.strftime("%d %b"), "b": float(d.balance)} for d in fc.days]
        reconciles = bank + inflow - outflow == end
    else:
        days, reconciles = [], None
        if desk.opening is not None:   # entered by a person; shown on its own, never projected without dated rows
            col("bank", "Bank Cash Today", "Bank balance", desk.opening, "cobalt", "input", 0, desk.opening, "total",
                "Today's bank balance as you entered it. Your file has no dated rows to project it forward.",
                "Entered by you", sub="Entered by you")
        if v is not None and v.cash_collected:
            col("in", "Cash Collected", "Confirmed inflows", v.cash_collected, "emerald", "confirmed", 0, v.cash_collected,
                "total", "Collected at the counter and by card in the period, as stated in the report.",
                v.awaiting_source or "", sub="Stated in the report")
        receivables_column()
        if v is not None and v.payroll:
            col("out", "Payroll", "Upcoming commitments", v.payroll, "amber",
                "assumption" if v.payroll_source.startswith("average") else "confirmed", 0, v.payroll, "total",
                v.payroll_source, sub="Monthly")

    what_if = None
    if scenario is not None:
        what_if = {"label": scenario.label, "text": f"What-If · {scenario.label} · lowest balance "
                   f"{'+' if scenario.low_change >= 0 else '−'}{aed(abs(scenario.low_change), cur)}",
                   "good": scenario.low_change >= 0}
    buffer = fc.buffer if fc is not None else (v.buffer if v is not None else None)
    return {
        "columns": cols, "days": days, "currency": cur, "reconciles": reconciles,
        "buffer": _f(buffer), "bufferText": aed(buffer, cur) if buffer is not None else "",
        "profit": _f(v.profit) if v is not None else None,
        "profitText": aed(v.profit, cur, sign=True) if v is not None and v.profit is not None else "",
        "profitLabel": v.profit_label if v is not None else "Operating Profit",
        "waterfall": fc is not None,
        "note": "" if fc is not None else (
            "Enter today's bank balance in Step 2 to see the running balance and the cash trough. ClearView never assumes one."
            if desk.opening is None else
            "No dated rows to project, so there is no running balance or trough: ClearView never invents dates."),
        "whatIf": what_if,
    }


SCRIPT = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<script type="importmap">{"imports":{"three":"./app/static/three/three.module.min.js","three/addons/":"./app/static/three/addons/"}}</script>
<style>
@font-face{font-family:Inter;src:url(app/static/fonts/inter.woff2) format('woff2');font-weight:100 900}
@font-face{font-family:Sora;src:url(app/static/fonts/sora.woff2) format('woff2');font-weight:100 800}
:root{--co:#1D4ED8;--em:#047857;--vi:#6D28D9;--am:#D97706;--cr:#DC2626;--ink:#0F172A;--mut:#64748B}
html,body{margin:0;height:100%;overflow:hidden;background:transparent;font-family:Inter,system-ui,sans-serif;color:var(--ink);
  -webkit-font-smoothing:antialiased}
#wrap{position:absolute;inset:0;border-radius:22px;overflow:hidden;isolation:isolate;background:
  radial-gradient(120% 80% at 50% 0%,#FFFFFF 0%,#F9FAFB 55%,#F1F3F6 100%);
  box-shadow:0 1px 2px rgba(15,23,42,.05),0 18px 44px -22px rgba(15,23,42,.22)}
canvas{display:block;outline:none;touch-action:none}
svg#hud{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:2}
#labels{position:absolute;inset:0;pointer-events:none;z-index:3}
.co-l{position:absolute;left:0;top:0;padding:8px 12px 9px;border-radius:14px;background:rgba(255,255,255,.94);
  box-shadow:0 1px 2px rgba(15,23,42,.06),0 10px 26px -12px rgba(15,23,42,.28);white-space:nowrap;will-change:transform;
  -webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);transition:opacity .25s}
.co-l .t{font:700 11px/1.2 Inter,sans-serif;letter-spacing:.09em;text-transform:uppercase;color:var(--mut);display:flex;gap:6px;align-items:center}
.co-l .t i{width:9px;height:9px;border-radius:3px;display:inline-block}
.co-l .v{font:650 22px/1.15 Sora,Inter,sans-serif;letter-spacing:-.02em;font-variant-numeric:tabular-nums;margin-top:3px}
.co-l .s{font:500 12px/1.3 Inter,sans-serif;color:var(--mut);margin-top:2px}
.co-l.big .v{font-size:28px}
.co-l.assume{box-shadow:0 1px 2px rgba(15,23,42,.06),0 10px 26px -12px rgba(15,23,42,.28),inset 0 0 0 1.5px rgba(109,40,217,.35)}
.co-l.assume .tag{display:inline-block;margin-left:4px;padding:1px 6px;border-radius:999px;background:#F3EEFF;color:var(--vi);
  font-size:10px;letter-spacing:.05em}
.co-l.deficit{animation:halo 1.8s ease-in-out infinite}
.co-l.deficit .v{color:var(--cr)}
@keyframes halo{0%,100%{box-shadow:0 0 0 0 rgba(220,38,38,.0),0 10px 26px -12px rgba(220,38,38,.45)}
  50%{box-shadow:0 0 0 6px rgba(220,38,38,.14),0 10px 30px -10px rgba(220,38,38,.55)}}
.co-l.pulse .t i{animation:amber 1.4s ease-in-out infinite}
@keyframes amber{0%,100%{box-shadow:0 0 0 0 rgba(217,119,6,.55)}50%{box-shadow:0 0 0 6px rgba(217,119,6,0)}}
.co-l.hide{opacity:0}
.co-l.buf{padding:5px 10px;border-radius:999px}
.co-l.buf .v{font-size:16px;margin:0}
#legend{position:absolute;left:14px;top:12px;z-index:4;display:flex;flex-wrap:wrap;gap:6px 14px;max-width:62%;
  font:600 12px/1.3 Inter,sans-serif;color:#334155;padding:8px 12px;border-radius:14px;background:rgba(255,255,255,.82);
  -webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);box-shadow:0 1px 2px rgba(15,23,42,.05)}
#legend span{display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
#legend i{width:10px;height:10px;border-radius:3px;display:inline-block}
#ctl{position:absolute;right:12px;top:12px;z-index:5;display:flex;gap:6px}
#ctl button{font:600 12px/1 Inter,sans-serif;color:#0F172A;background:rgba(255,255,255,.9);border:0;border-radius:999px;
  padding:9px 13px;cursor:pointer;box-shadow:0 1px 2px rgba(15,23,42,.06),0 6px 16px -8px rgba(15,23,42,.3);transition:transform .15s}
#ctl button:hover{transform:translateY(-1px)}#ctl button:focus-visible{outline:2px solid var(--co);outline-offset:2px}
#strip{position:absolute;left:14px;bottom:12px;z-index:4;display:flex;gap:8px;flex-wrap:wrap;max-width:calc(100% - 28px)}
#strip div{font:600 12px/1.25 Inter,sans-serif;color:#334155;padding:7px 11px;border-radius:12px;background:rgba(255,255,255,.88);
  box-shadow:0 1px 2px rgba(15,23,42,.05)}
#strip b{font:650 16px/1 Sora,Inter,sans-serif;font-variant-numeric:tabular-nums;margin-left:6px}
#note,#whatif{position:absolute;left:50%;transform:translateX(-50%);z-index:4;font:600 13px/1.35 Inter,sans-serif;padding:8px 14px;
  border-radius:999px;box-shadow:0 1px 2px rgba(15,23,42,.06),0 8px 20px -10px rgba(15,23,42,.3);text-align:center;max-width:86%}
#note{bottom:58px;background:#fff;color:#334155}
#whatif{top:58px;background:#ECFDF5;color:#065F46}#whatif.bad{background:#FEF2F2;color:#991B1B}
#tip{position:absolute;z-index:20;pointer-events:none;max-width:300px;padding:11px 13px;border-radius:14px;background:#fff;
  box-shadow:0 1px 2px rgba(15,23,42,.08),0 16px 36px -14px rgba(15,23,42,.35);font:500 12.5px/1.45 Inter,sans-serif;color:#334155;
  opacity:0;transition:opacity .15s}
#tip b{display:block;font:650 14px/1.3 Sora,Inter,sans-serif;color:#0F172A}
#tip .k{display:inline-block;margin:5px 0 3px;padding:1px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#F1F5F9}
#tip ul{margin:4px 0 0;padding-left:16px}#tip li{font-variant-numeric:tabular-nums}
#fallback{position:absolute;inset:0;display:none;place-items:center;font:500 14px Inter,sans-serif;color:#64748B}
@media (max-width:640px){#legend{max-width:calc(100% - 28px);top:54px;font-size:10.5px;gap:4px 10px;padding:6px 10px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;pointer-events:auto}
  #legend::-webkit-scrollbar{display:none}
  .co-l .s{display:none}#strip div{padding:5px 9px}
  .co-l{padding:6px 9px 7px;border-radius:12px}.co-l .v{font-size:17px}.co-l.big .v{font-size:20px}.co-l .t{font-size:10px}
  .co-l .s{font-size:11px}#strip b{font-size:14px}#whatif{top:auto;bottom:58px}}
</style></head><body><div id="wrap" data-cv-bridge="1">
<div id="legend" aria-label="Colour legend">
 <span><i style="background:#1D4ED8"></i>Bank cash today</span>
 <span><i style="background:#047857"></i>Confirmed inflows &amp; profit</span>
 <span><i style="background:#6D28D9"></i>Delayed insurance / credit 31–90d</span>
 <span><i style="background:#D97706"></i>Bills · loan · payroll</span>
 <span><i style="background:#DC2626"></i>Cash dip below zero</span>
</div>
<div id="ctl"><button id="replay" type="button">↻ Replay</button><button id="skip" type="button">Skip</button><button id="reset" type="button">Reset view</button></div>
<svg id="hud" aria-hidden="true"></svg><div id="labels"></div>
<div id="strip"></div><div id="note" hidden></div><div id="whatif" hidden></div><div id="tip"></div>
<div id="fallback">3D view unavailable in this browser: the cards beside it show the same figures.</div>
</div>
<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
const DATA = __DATA__;
const wrap = document.getElementById('wrap'), hud = document.getElementById('hud'), labels = document.getElementById('labels');
const tip = document.getElementById('tip');
const HEX = {cobalt:0x1D4ED8, emerald:0x047857, violet:0x6D28D9, amber:0xD97706, crimson:0xDC2626};
const CSSC = {cobalt:'#1D4ED8', emerald:'#047857', violet:'#6D28D9', amber:'#D97706', crimson:'#DC2626'};
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const phone = () => wrap.clientWidth < 640;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

let renderer;
try { renderer = new THREE.WebGLRenderer({antialias:true, alpha:true, powerPreference:'high-performance'}); }
catch (e) { document.getElementById('fallback').style.display = 'grid'; throw e; }
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2.5));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.NoToneMapping;
wrap.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0xF4F6F8, 26, 60);
const camera = new THREE.PerspectiveCamera(34, 1, .1, 200);
const controls = new OrbitControls(camera, renderer.domElement);
Object.assign(controls, {enableDamping:true, dampingFactor:.075, rotateSpeed:.7, zoomSpeed:.8, enablePan:false,
  minPolarAngle:.12, maxPolarAngle:1.5, minDistance:6, maxDistance:60});

// ---------- geometry from Python numbers (nothing computed here but layout)
const cols = DATA.columns;
const n = cols.length, GAP = 2.9, W = 1.9, DEP = 1.25;
const levels = cols.flatMap(c => [c.base || 0, c.top || 0]).concat(DATA.days.map(d => d.b));
if (DATA.buffer != null && DATA.waterfall) levels.push(DATA.buffer);
const span = Math.max(1, ...levels.map(Math.abs));
const K = 4.6 / span;
const x0 = -(n - 1) * GAP / 2;
const colX = i => x0 + i * GAP;

// Rim-lit glass / matte shader.
const VS = `varying vec3 vN; varying vec3 vV; varying float vY;
void main(){ vec4 mv = modelViewMatrix * vec4(position,1.); vN = normalize(normalMatrix*normal); vV = -mv.xyz; vY = position.y;
 gl_Position = projectionMatrix * mv; }`;
const FS = `uniform vec3 uColor; uniform float uAlpha; uniform float uRim; uniform float uGlow; uniform float uTime; uniform float uPulse;
varying vec3 vN; varying vec3 vV; varying float vY;
void main(){ vec3 n = normalize(vN); vec3 v = normalize(vV);
 vec3 L = normalize(vec3(.45,.9,.6)); float lam = .80 + .20*max(dot(n,L),0.) + .08*max(n.y,0.);
 float rim = pow(1. - max(dot(n,v),0.), 2.4);
 float top = smoothstep(-.5,.5,vY);
 float p = uPulse * (.5 + .5*sin(uTime*4.2));
 vec3 c = mix(uColor * lam, vec3(1.), .06*top) + vec3(1.)*rim*uRim + uColor*uGlow*p;
 gl_FragColor = vec4(c, clamp(uAlpha + rim*.35 + p*.12, 0., 1.)); }`;
function mat(color, glass, pulse) {
  return new THREE.ShaderMaterial({vertexShader:VS, fragmentShader:FS, transparent:glass, depthWrite:!glass,
    uniforms:{uColor:{value:new THREE.Color(color)}, uAlpha:{value: glass ? .82 : 1}, uRim:{value: glass ? .4 : .2},
      uGlow:{value:.32}, uTime:{value:0}, uPulse:{value: pulse ? 1 : 0}}});
}

// Floor: a plain white plane, no gridlines.
const floor = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.MeshBasicMaterial({color:0xFFFFFF, transparent:true, opacity:.55, depthWrite:false}));
floor.rotation.x = -Math.PI/2; scene.add(floor);

const shadowTex = (() => { const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  const r = g.createRadialGradient(64,64,4,64,64,64); r.addColorStop(0,'rgba(15,23,42,.22)'); r.addColorStop(1,'rgba(15,23,42,0)');
  g.fillStyle = r; g.fillRect(0,0,128,128); return new THREE.CanvasTexture(c); })();

const meshes = [], anim = [], pulses = [], halos = [];
cols.forEach((c, i) => {
  const lo = Math.min(c.base, c.top) * K, hi = Math.max(c.base, c.top) * K;
  const h = Math.max(.04, hi - lo);
  const glass = c.step !== 'total';
  const down = c.top < c.base;   // a step down (or a balance below zero) grows downward from its start
  const g = new THREE.Group(); g.position.set(colX(i), down ? hi : lo, 0); scene.add(g);
  const geo = new THREE.BoxGeometry(W, h, DEP); geo.translate(0, down ? -h/2 : h/2, 0);
  const m = mat(HEX[c.color], glass, c.pulse || c.halo);
  const mesh = new THREE.Mesh(geo, m); mesh.userData.col = c; g.add(mesh); meshes.push(mesh);
  const edgeMat = c.kind === 'assumption'
    ? new THREE.LineDashedMaterial({color:HEX[c.color], dashSize:.16, gapSize:.12, transparent:true, opacity:.9})
    : new THREE.LineBasicMaterial({color:0xFFFFFF, transparent:true, opacity:.75});
  const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo), edgeMat);
  if (c.kind === 'assumption') edges.computeLineDistances();
  g.add(edges);
  const sh = new THREE.Mesh(new THREE.PlaneGeometry(W*2.1, DEP*2.6), new THREE.MeshBasicMaterial({map:shadowTex, transparent:true, depthWrite:false}));
  sh.rotation.x = -Math.PI/2; sh.position.set(colX(i), .004, 0); scene.add(sh);
  if (c.halo) {
    const ring = new THREE.Mesh(new THREE.RingGeometry(1.25, 1.55, 64), new THREE.MeshBasicMaterial({color:HEX.crimson, transparent:true, opacity:.5, side:THREE.DoubleSide, depthWrite:false}));
    ring.rotation.x = -Math.PI/2; ring.position.set(colX(i), .01, 0); scene.add(ring); halos.push(ring);
  }
  if (c.pulse || c.halo) pulses.push(m);
  anim.push({g, i});
  c._down = down;
  c._anchor = new THREE.Vector3(colX(i), down ? lo : hi, 0);
});
// Connectors between running levels (the aside column is skipped: it is never added).
const run = cols.map((c, i) => ({c, i})).filter(o => o.c.step !== 'aside');
for (let j = 0; j + 1 < run.length && DATA.waterfall; j++) {
  const a = run[j], b = run[j + 1], y = a.c.top * K;
  if (b.c.step === 'total') continue;
  const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(colX(a.i) + W/2, y, 0), new THREE.Vector3(colX(b.i) - W/2, y, 0)]);
  const l = new THREE.Line(geo, new THREE.LineDashedMaterial({color:0x94A3B8, dashSize:.12, gapSize:.08})); l.computeLineDistances(); scene.add(l);
}
// Day-30 close marker on the trough column.
const trough = cols.find(c => c.id === 'trough');
if (trough && trough.end != null) {
  const i = cols.indexOf(trough);
  const hw = W * .58, hd = DEP * .62, y = trough.end * K;
  const loop = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(-hw, 0, -hd), new THREE.Vector3(hw, 0, -hd),
    new THREE.Vector3(hw, 0, hd), new THREE.Vector3(-hw, 0, hd)]), new THREE.LineDashedMaterial({color:0x334155, dashSize:.14, gapSize:.09}));
  loop.computeLineDistances(); loop.position.set(colX(i), y, 0); scene.add(loop);   // day-N closing level
}
// Trajectory ribbon: the daily forecast balance, behind the bridge.
let ribbon = null;
if (DATA.days.length > 1) {
  const xa = colX(0) - W/2, xb = colX(n - 1) + W/2, z = -2.3;
  const pts = DATA.days.map((d, k) => new THREE.Vector3(xa + (xb - xa) * k / (DATA.days.length - 1), d.b * K, z));
  const curve = new THREE.CatmullRomCurve3(pts, false, 'centripetal');
  const seg = Math.max(64, DATA.days.length * 8);
  const tube = new THREE.TubeGeometry(curve, seg, .065, 10, false);
  const colors = [], pos = tube.attributes.position, buf = DATA.buffer;
  for (let k = 0; k < pos.count; k++) {
    const y = pos.getY(k) / K;
    const c = new THREE.Color(y < 0 ? HEX.crimson : (buf != null && y < buf ? HEX.amber : HEX.emerald));
    colors.push(c.r, c.g, c.b);
  }
  tube.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  ribbon = new THREE.Mesh(tube, new THREE.MeshBasicMaterial({vertexColors:true}));
  scene.add(ribbon);
  // soft curtain under the ribbon
  const cg = new THREE.BufferGeometry(), cv = [], ci = [];
  const m2 = 160;
  for (let k = 0; k <= m2; k++) { const p = curve.getPoint(k / m2); cv.push(p.x, p.y, z, p.x, 0, z); }
  for (let k = 0; k < m2; k++) { const a = 2*k; ci.push(a, a+1, a+2, a+1, a+3, a+2); }
  cg.setAttribute('position', new THREE.Float32BufferAttribute(cv, 3)); cg.setIndex(ci);
  scene.add(new THREE.Mesh(cg, new THREE.MeshBasicMaterial({color:0x1D4ED8, transparent:true, opacity:.06, side:THREE.DoubleSide, depthWrite:false})));
}
let bufAnchor = null;
if (DATA.buffer != null && DATA.waterfall) {
  const xa = colX(0) - W, xb = colX(n - 1) + W, y = DATA.buffer * K;
  const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(xa, y, -2.3), new THREE.Vector3(xb, y, -2.3)]),
    new THREE.LineDashedMaterial({color:0xD97706, dashSize:.22, gapSize:.14, transparent:true, opacity:.8}));
  l.computeLineDistances(); scene.add(l);
  bufAnchor = new THREE.Vector3(xb, y, -2.3);
}
// Light beam for the intro.
const beam = new THREE.Mesh(new THREE.PlaneGeometry(.9, 14), new THREE.ShaderMaterial({transparent:true, depthWrite:false, blending:THREE.AdditiveBlending,
  uniforms:{uA:{value:0}}, vertexShader:`varying vec2 vU; void main(){ vU = uv; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
  fragmentShader:`uniform float uA; varying vec2 vU; void main(){ float x = 1. - abs(vU.x*2.-1.); float y = smoothstep(0.,.25,vU.y)*(1.-smoothstep(.7,1.,vU.y));
    float a = pow(x,2.)*y*uA; gl_FragColor = vec4(vec3(.55,.68,1.)*a, a); }`}));
beam.position.set(x0 - GAP, 4, .9); scene.add(beam);

// ---------- HUD callouts with collision-free placement
const items = cols.map(c => ({id:c.id, anchor:c._anchor, down:c._down, prio: {trough:0, bank:1, out:2, in:3, rec:4}[c.id] ?? 5, c}));
if (bufAnchor) items.push({id:'buffer', anchor:bufAnchor, down:false, prio:6, c:{label:'Safety buffer', text:DATA.bufferText, color:'amber', buf:true}});
items.forEach(it => {
  const c = it.c, el = document.createElement('div');
  el.className = 'co-l' + (c.buf ? ' buf' : '') + (c.id === 'trough' || c.id === 'bank' ? ' big' : '') + (c.kind === 'assumption' ? ' assume' : '')
    + (c.halo ? ' deficit' : '') + (c.pulse ? ' pulse' : '');
  el.dataset.id = it.id;
  el.innerHTML = c.buf ? `<div class="t"><i style="background:${CSSC.amber}"></i>${esc(c.label)}&nbsp;<span class="v">${esc(c.text)}</span></div>`
    : `<div class="t"><i style="background:${CSSC[c.color]}"></i>${esc(c.label)}${c.kind === 'assumption' ? '<span class="tag">assumed timing</span>' : ''}</div>`
      + `<div class="v" style="color:${c.color === 'crimson' ? CSSC.crimson : '#0F172A'}">${esc(c.text)}</div>` + (c.sub ? `<div class="s">${esc(c.sub)}</div>` : '');
  labels.appendChild(el); it.el = el;
});
const strip = document.getElementById('strip');
const chips = [];
if (DATA.profitText) chips.push(`<div>${esc(DATA.profitLabel)}<b style="color:${DATA.profit < 0 ? CSSC.crimson : CSSC.emerald}">${esc(DATA.profitText)}</b></div>`);
if (trough && trough.end != null) chips.push(`<div>Forecast close<b style="color:${trough.end < 0 ? CSSC.crimson : '#0F172A'}">${esc(trough.endText)}</b></div>`);
strip.innerHTML = chips.join('');
if (DATA.note) { const e = document.getElementById('note'); e.hidden = false; e.textContent = DATA.note; }
if (DATA.whatIf) { const e = document.getElementById('whatif'); e.hidden = false; e.textContent = DATA.whatIf.text; e.classList.toggle('bad', !DATA.whatIf.good); }

function measure() { items.forEach(it => { it.w = it.el.offsetWidth; it.h = it.el.offsetHeight; }); }
const v3 = new THREE.Vector3();
function project(p) { v3.copy(p).project(camera); return {x:(v3.x*.5+.5)*wrap.clientWidth, y:(-v3.y*.5+.5)*wrap.clientHeight, front: v3.z > -1 && v3.z < 1}; }
const hit = (a, b, g) => a.x < b.x + b.w + g && b.x < a.x + a.w + g && a.y < b.y + b.h + g && b.y < a.y + a.h + g;
function obstacles() {
  const base = wrap.getBoundingClientRect();
  return ['legend','ctl','strip','note','whatif'].map(id => document.getElementById(id)).filter(e => e && !e.hidden && e.offsetWidth)
    .map(e => { const r = e.getBoundingClientRect(); return {x:r.left - base.left, y:r.top - base.top, w:r.width, h:r.height}; });
}
let placed = [];
function layout(alpha) {
  const Wd = wrap.clientWidth, Hd = wrap.clientHeight, M = 6, G = 8;
  const obs = obstacles(); placed = [];
  const order = items.slice().sort((a, b) => a.prio - b.prio);
  let lines = '';
  for (const it of order) {
    const p = project(it.anchor);
    it.ax = p.x; it.ay = p.y;
    const cands = [];
    const dirs = it.down ? [1, -1] : [-1, 1];
    for (const dir of dirs) for (let lvl = 0; lvl < 14; lvl++) for (const dx of [0, -.3, .3, -.55, .55, -.8, .8, -1.05, 1.05, -1.6, 1.6]) {
      const off = (phone() ? 16 : 26) + lvl * (it.h + G);
      const x = Math.max(M, Math.min(Wd - M - it.w, p.x - it.w/2 + dx * it.w)), y = dir < 0 ? p.y - off - it.h : p.y + off;
      cands.push({x, y, w:it.w, h:it.h, key:`${dir}:${lvl}:${dx}`});
    }
    const ok = r => p.front && r.x >= M && r.y >= M && r.x + r.w <= Wd - M && r.y + r.h <= Hd - M
      && !placed.some(q => hit(r, q, G)) && !obs.some(q => hit(r, q, 4));
    let best = it.last && cands.find(r => r.key === it.last && ok(r));
    if (!best) best = cands.find(ok);
    if (!best) { it.vis = false; it.el.classList.add('hide'); it.rect = null; continue; }
    it.vis = true; it.last = best.key; it.rect = best; placed.push(best);
    it.el.classList.remove('hide');
    it.el.style.opacity = alpha;
    it.el.style.transform = `translate3d(${Math.round(best.x)}px,${Math.round(best.y)}px,0)`;
    const ex = Math.max(best.x + 10, Math.min(best.x + best.w - 10, p.x)), ey = best.y > p.y ? best.y : best.y + best.h;
    const col = it.c.color ? CSSC[it.c.color] : '#64748B';
    lines += `<line x1="${p.x.toFixed(1)}" y1="${p.y.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" stroke="${col}" stroke-width="1.25" stroke-opacity="${(.75*alpha).toFixed(2)}"/>`
      + `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.4" fill="#fff" stroke="${col}" stroke-width="1.6" opacity="${alpha}"/>`;
  }
  hud.innerHTML = lines;
}

// ---------- camera framing: fit the bridge, leaving room for callouts
scene.updateMatrixWorld(true);   // groups carry the column positions: resolve them before measuring
const box = new THREE.Box3();
meshes.forEach(m => box.expandByObject(m)); if (ribbon) box.expandByObject(ribbon);
box.expandByPoint(new THREE.Vector3(0, 0, 0));
const centre = box.getCenter(new THREE.Vector3());
const corners = []; for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) corners.push(new THREE.Vector3(x, y, z));
const HOME = {az: -.42, pol: 1.08};
function fit(az = HOME.az, pol = HOME.pol) {
  const Wd = wrap.clientWidth, Hd = wrap.clientHeight;
  const padT = (phone() ? 120 : 120), padB = (phone() ? 70 : 76), padX = phone() ? 10 : 70;
  const dir = new THREE.Vector3(Math.sin(pol) * Math.sin(az), Math.cos(pol), Math.sin(pol) * Math.cos(az));
  const target = centre.clone();
  controls.target.copy(target);
  let lo = box.getSize(new THREE.Vector3()).length() * .5, hi = 160;
  for (let k = 0; k < 28; k++) {
    const d = (lo + hi) / 2;
    camera.position.copy(target).addScaledVector(dir, d); camera.lookAt(target); camera.updateMatrixWorld(); camera.updateProjectionMatrix();
    const inside = corners.every(c => { const p = project(c); return p.front && p.x > padX && p.x < Wd - padX && p.y > padT && p.y < Hd - padB; });
    if (inside) hi = d; else lo = d;
  }
  camera.position.copy(target).addScaledVector(dir, hi);
  controls.maxDistance = hi * 2.6; controls.minDistance = hi * .45;
  controls.update();
}
function resize() {
  const w = wrap.clientWidth, h = wrap.clientHeight;
  renderer.setSize(w, h, false); renderer.domElement.style.width = w + 'px'; renderer.domElement.style.height = h + 'px';
  camera.aspect = w / h; camera.fov = phone() ? 42 : 34; camera.updateProjectionMatrix();
  measure(); fit();
}

// ---------- intro choreography (1.2 s), replay / skip
const DUR = 1200;
let t0 = performance.now(), introOn = !reduce;
function setIntro(k) {
  anim.forEach(({g, i}) => { const s = Math.min(1, Math.max(0, (k * 1.35 - i * .07))); const e = 1 - Math.pow(1 - s, 3); g.scale.set(1, Math.max(.001, e), 1); });
  beam.position.x = x0 - GAP + (n + 1) * GAP * Math.min(1, k * 1.15);
  beam.material.uniforms.uA.value = k < .85 ? Math.sin(Math.min(1, k / .85) * Math.PI) * .9 : 0;
  beam.visible = beam.material.uniforms.uA.value > 0;
  if (ribbon) ribbon.scale.set(1, Math.max(.001, Math.min(1, (k - .3) / .7)), 1);
}
document.getElementById('replay').onclick = () => { t0 = performance.now(); introOn = !reduce; if (reduce) setIntro(1); };
document.getElementById('skip').onclick = () => { introOn = false; setIntro(1); };
document.getElementById('reset').onclick = () => fit();
if (!introOn) setIntro(1);

// ---------- hover tooltip
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
renderer.domElement.addEventListener('pointermove', e => {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
  ray.setFromCamera(mouse, camera);
  const h = ray.intersectObjects(meshes)[0];
  if (!h) { tip.style.opacity = 0; return; }
  const c = h.object.userData.col;
  const kind = {input:'Your input', confirmed:'Confirmed file figure', assumption:'Cycle-timing assumption'}[c.kind];
  tip.innerHTML = `<b>${esc(c.label)} · ${esc(c.text)}</b><span class="k">${esc(kind)}</span><div>${esc(c.detail)}</div>`
    + (c.items && c.items.length ? '<ul>' + c.items.map(x => `<li>${esc(x.day)} · ${esc(x.label)} · ${DATA.currency} ${Math.round(x.amount).toLocaleString('en-US')}</li>`).join('') + '</ul>' : '')
    + (c.source ? `<div style="margin-top:4px;color:#94A3B8">Source: ${esc(c.source)}</div>` : '');
  const x = Math.min(e.clientX - r.left + 16, r.width - 310), y = Math.min(e.clientY - r.top + 14, r.height - tip.offsetHeight - 8);
  tip.style.left = Math.max(8, x) + 'px'; tip.style.top = Math.max(8, y) + 'px'; tip.style.opacity = 1;
});
renderer.domElement.addEventListener('pointerleave', () => tip.style.opacity = 0);

// ---------- loop: render only while something moves; pause offscreen
let visible = true, dirty = true;
new IntersectionObserver(es => { visible = es[0].isIntersecting; }).observe(wrap);
controls.addEventListener('change', () => dirty = true);
new ResizeObserver(() => { resize(); dirty = true; }).observe(wrap);
function tick(now) {
  requestAnimationFrame(tick);
  if (!visible) return;
  const t = now / 1000;
  let k = 1;
  if (introOn) { k = Math.min(1, (now - t0) / DUR); setIntro(k); if (k >= 1) introOn = false; dirty = true; }
  pulses.forEach(m => m.uniforms.uTime.value = reduce ? 1.2 : t);
  halos.forEach(r => { const s = reduce ? 0 : (t * .7) % 1; r.scale.setScalar(1 + s * .9); r.material.opacity = .55 * (1 - s); });
  const moving = controls.update();
  if (pulses.length || halos.length) dirty = true;
  if (!dirty && !moving) return;
  renderer.render(scene, camera);
  layout(k < .8 ? 0 : (k - .8) / .2);
  dirty = false;
}
resize();
document.fonts && document.fonts.ready.then(() => { measure(); dirty = true; });
requestAnimationFrame(tick);

// ---------- hooks for automated browser checks (read-only)
window.__cvBridge = {
  callouts: () => items.map(it => ({id: it.id, visible: !!it.vis, rect: it.rect && {x: it.rect.x, y: it.rect.y, w: it.rect.w, h: it.rect.h},
    cls: it.el.className, anchor: {x: it.ax, y: it.ay}})),
  view(az, pol, zoom = 1) {
    const d = camera.position.distanceTo(controls.target) * zoom;
    camera.position.set(controls.target.x + d * Math.sin(pol) * Math.sin(az), controls.target.y + d * Math.cos(pol), controls.target.z + d * Math.sin(pol) * Math.cos(az));
    camera.lookAt(controls.target); controls.update(); renderer.render(scene, camera); layout(1);
  },
  reset: () => { fit(); renderer.render(scene, camera); layout(1); },
  skip: () => { introOn = false; setIntro(1); renderer.render(scene, camera); layout(1); },
  dpr: () => renderer.getPixelRatio(),
  data: DATA,
};
</script></body></html>"""


def render(desk, data: dict, scenario=None, height: int = 600) -> dict:
    d = bridge_data(desk, data, scenario)
    if not d["columns"]:
        return d
    payload = json.dumps(d).replace("</", "<\\/")
    components.html(SCRIPT.replace("__DATA__", payload), height=height)
    return d
