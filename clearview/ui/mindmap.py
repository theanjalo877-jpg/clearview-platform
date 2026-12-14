"""Interactive 3D Cash & Margin Mind Map (Three.js r170, vendored under static/three — no network requests).

Left: money coming in (cash collected · delayed insurance / credit receivables). Centre: the liquidity reservoir
(today's bank balance, operating profit, safety-buffer floor). Right: commitments going out (payroll, rent, supplier
bills) and department / job margins. Particles stream Revenue → Reservoir → Outflows; a What-If test changes their
speed and colour. Every figure comes from the same desk and verdict as the cards — nothing is computed in the browser —
and each node says whether it is a confirmed file figure, your input, or a cycle-timing assumption.

The frame is a static srcdoc iframe: it never calls the server, sets no cookies, and all actions stay on Streamlit's
Python session channel.
"""
from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal

import streamlit.components.v1 as components

from ..verdict import aed

ZERO = Decimal(0)


def _f(v) -> float | None:
    return None if v is None else float(v)


def mind_data(desk, data: dict, scenario=None) -> dict:
    """Plain numbers for the scene (JSON), built only from the desk, its verdict and the confirmed datasets."""
    v = desk.verdict
    cur = desk.settings["base_currency"]
    as_of = desk.as_of
    left, right = [], []

    def node(side, key, label, value, color, kind, detail, source=""):
        if value is None or value == 0:
            return
        (left if side == "left" else right).append({
            "id": key, "label": label, "value": _f(abs(value)), "text": aed(abs(value), cur), "color": color,
            "kind": kind, "detail": detail, "source": source})

    # ---- inflows
    coll, pnl = data.get("collections"), data.get("pnl")
    if v is not None and v.cash_collected is not None:
        node("left", "cash", "Cash Collected", v.cash_collected, "emerald", "confirmed",
             "Collected at the counter and by card in the period, as stated in the report.", coll.source() if coll else "")
    elif pnl is not None:
        from ..pnl import summary_of
        s = summary_of(pnl.records, cur)
        node("left", "cash", "Cash & Card Income", s["by_channel"]["cash"], "emerald", "confirmed",
             "Self-pay, card and POS income lines in the P&L period.", pnl.source())
    plan = data.get("cash_plan")
    if plan is not None and desk.forecast is not None:
        ins = sum((r.values["amount"] for r in plan.records if r.currency == cur and r.values["amount"] > 0
                   and as_of <= r.values["date"] <= desk.forecast.end.day), ZERO)
        node("left", "deposits", "Planned Deposits", ins, "emerald", "confirmed",
             f"Dated money-in rows within the {desk.forecast.horizon}-day window.", plan.source())
    rec = data.get("receivables")
    if rec is not None:
        buckets = defaultdict(lambda: ZERO)
        for r in rec.records:
            if r.currency != cur:
                continue
            d = (r.values["due_date"] - as_of).days
            key = "Overdue" if d < 0 else "Due 0–30 days" if d <= 30 else "Due 31–60 days" if d <= 60 else "Due 61–90+ days"
            buckets[key] += r.values["open_amount"]
        for i, name in enumerate(("Overdue", "Due 0–30 days", "Due 31–60 days", "Due 61–90+ days")):
            node("left", f"rec{i}", f"Receivables · {name}", buckets.get(name), "cobalt", "confirmed",
                 "Open insurance claims / customer invoices, grouped by the due dates written in your file.", rec.source())
    elif v is not None and v.awaiting:
        dated = "assumption" if not v.awaiting_dated else "confirmed"
        node("left", "pipeline", "Insurance & Credit Pipeline", v.awaiting, "cobalt", dated,
             (f"Pending amount is a confirmed file figure; its arrival within the {v.cycle_label.split('·')[-1].strip()} "
              "window is a cycle-timing assumption." if v.cycle_label else
              "Pending amount from the file; choose a collection cycle to see its timing."), v.awaiting_source)

    # ---- outflows
    if v is not None and v.payroll:
        node("right", "payroll", "Payroll", v.payroll, "amber",
             "assumption" if v.payroll_source.startswith("average") else "confirmed", v.payroll_source)
    if plan is not None and desk.forecast is not None:
        rent = sum((-r.values["amount"] for r in plan.records if r.currency == cur and r.values["amount"] < 0
                    and "rent" in str(r.values.get("description", "")).lower()
                    and as_of <= r.values["date"] <= desk.forecast.end.day), ZERO)
        node("right", "rent", "Rent", rent, "amber", "confirmed", "Rent rows dated inside the forecast window.", plan.source())
    elif pnl is not None:
        from ..pnl import summary_of
        s = summary_of(pnl.records, cur)
        months = Decimal((pnl.mapping or {}).get("period_days") or 0) / Decimal("30.4")
        if s["rent"] and months >= 1:
            node("right", "rent", "Rent (monthly avg.)", (s["rent"] / months).quantize(Decimal("1")), "amber", "assumption",
                 "P&L rent divided by the months in the period (no rent dates in the file).", pnl.source())
    pay = data.get("payables")
    if pay is not None:
        bills = sum((r.values["open_amount"] for r in pay.records if r.currency == cur), ZERO)
        node("right", "bills", "Supplier Bills", bills, "amber", "confirmed", "Open supplier bills in your file.", pay.source())
    jobs = data.get("jobs")
    if jobs is not None:
        cats = defaultdict(lambda: [ZERO, ZERO])
        for r in jobs.records:
            if r.currency == cur and r.values.get("cost") is not None:
                c = cats[str(r.values.get("category") or "Jobs")]
                c[0] += r.values["revenue"]
                c[1] += r.values["cost"]
        floor = float(desk.settings["margin_floor_pct"])
        for name, (revenue, cost) in sorted(cats.items(), key=lambda kv: -kv[1][0])[:4]:
            if revenue:
                m = float((revenue - cost) / revenue * 100)
                right.append({"id": f"m_{name}", "label": name, "value": float(revenue), "text": f"{m:.1f}%",
                              "color": "emerald" if m >= floor else "amber", "kind": "confirmed", "margin": True,
                              "detail": f"Revenue {aed(revenue, cur)} · cost {aed(cost, cur)} (floor {floor:g}%).",
                              "source": jobs.source()})

    centre = {
        "bank": _f(desk.opening), "bankText": aed(desk.opening, cur) if desk.opening is not None else "Not entered",
        "profit": _f(v.profit) if v else None, "profitText": aed(v.profit, cur, sign=True) if v and v.profit is not None else "Unknown",
        "profitLabel": v.profit_label if v else "Operating Profit",
        "buffer": _f(v.buffer) if v else None, "bufferText": aed(v.buffer, cur) if v and v.buffer is not None else "Not set",
        "low": _f(v.low) if v else None, "lowText": aed(v.low, cur) if v and v.low is not None else "—",
        "lowDay": v.low_day.strftime("%d %b") if v and v.low_day else "",
        "tone": v.tone if v else "unknown",
    }
    what_if = None
    if scenario is not None:
        what_if = {"label": scenario.label, "lowChange": float(scenario.low_change), "endChange": float(scenario.end_change),
                   "text": f"{scenario.label} · lowest balance {'+' if scenario.low_change >= 0 else '−'}"
                           f"{aed(abs(scenario.low_change), cur)}"}
    return {"left": left, "right": right, "centre": centre, "whatIf": what_if, "currency": cur,
            "assumptions": [a["label"] for a in (v.assumptions if v else [])]}


SCRIPT = r"""
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<script type="importmap">{"imports":{"three":"./app/static/three/three.module.min.js","three/addons/":"./app/static/three/addons/"}}</script>
<style>
@font-face{font-family:Inter;src:url(app/static/fonts/inter.woff2) format('woff2');font-weight:100 900}
@font-face{font-family:Sora;src:url(app/static/fonts/sora.woff2) format('woff2');font-weight:100 800}
html,body{margin:0;height:100%;overflow:hidden;background:#F8FAFC;font-family:Inter,system-ui,sans-serif;color:#0F172A}
#wrap{position:absolute;inset:0;border-radius:18px;overflow:hidden;isolation:isolate;z-index:0;
 background:radial-gradient(70% 60% at 50% 45%,#FFFFFF 0%,#F8FAFC 60%,#EEF2F7 100%)}
canvas{display:block}
.lbl{pointer-events:none;text-align:center;font-size:11px;line-height:1.25;color:#334155;white-space:nowrap;
 text-shadow:0 1px 0 #fff}
.lbl b{display:block;font-family:Sora,Inter,sans-serif;font-size:13px;font-weight:650;color:#0F172A;letter-spacing:-.02em}
.lbl.below{transform:translateY(30px)}
.lbl.l{transform:translateX(-50%);text-align:right}.lbl.r{transform:translateX(50%);text-align:left}.lbl.above{transform:translateY(-26px)}
.lbl.assumption::after{content:"assumed timing";display:block;font:600 9.5px Inter,sans-serif;color:#2563EB;letter-spacing:.04em}
.hub{pointer-events:none;text-align:center;background:#FFFFFFE6;border:1px solid #E2E8F0;border-radius:14px;padding:8px 12px;
 box-shadow:0 14px 30px -18px #0F172A66;backdrop-filter:blur(8px);transform:translateY(-50%);min-width:160px;font-size:11px}
.hub.under{transform:translateY(55%)}
.hub .k{font-size:9.5px;letter-spacing:.16em;text-transform:uppercase;color:#64748B;font-weight:700}
.hub .row{display:flex;justify-content:space-between;gap:12px;font-size:11.5px;color:#475569;margin-top:3px}
.hub .row b{font-family:Sora,Inter,sans-serif;color:#0F172A;font-variant-numeric:tabular-nums}
.hub .row b.em{color:#059669}.hub .row b.am{color:#B45309}
.tip{position:absolute;pointer-events:none;z-index:20;display:none;max-width:270px;padding:10px 12px;border-radius:14px;
 background:rgba(255,255,255,.72);border:1px solid rgba(226,232,240,.9);backdrop-filter:blur(14px) saturate(1.4);
 -webkit-backdrop-filter:blur(14px) saturate(1.4);box-shadow:0 18px 40px -18px rgba(15,23,42,.45);font-size:12px;line-height:1.5}
.tip .t{font-weight:700;color:#0F172A}.tip .n{font-family:Sora,Inter,sans-serif;font-size:20px;font-weight:700;letter-spacing:-.03em}
.tip .k{display:inline-block;margin-top:4px;padding:1px 8px;border-radius:999px;font-size:10.5px;font-weight:700}
.tip .k.confirmed{background:#ECFDF5;color:#047857}.tip .k.assumption{background:#EFF6FF;color:#1D4ED8}
.tip .s{color:#64748B;font-size:11px;margin-top:3px}
.em{color:#059669}.co{color:#2563EB}.am{color:#D97706}
.pill{position:absolute;right:12px;top:12px;z-index:6;border:1px solid #E2E8F0;background:#FFFFFFE6;border-radius:999px;
 padding:6px 12px;font:600 12px Inter,sans-serif;color:#0F172A;cursor:pointer;box-shadow:0 6px 18px -10px #0F172A55}
.pill:hover{border-color:#2563EB;color:#2563EB}
.legend{position:absolute;left:12px;top:12px;z-index:4;pointer-events:none;font-size:11px;color:#475569;line-height:1.8;
 background:#FFFFFFCC;border:1px solid #E2E8F0;border-radius:12px;padding:6px 10px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.legend .dash{border:1.5px dashed #2563EB;background:transparent}
.whatif{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);z-index:4;pointer-events:none;font-size:12px;
 background:#FFFFFFEE;border:1px solid #E2E8F0;border-radius:999px;padding:6px 14px;box-shadow:0 8px 24px -14px #0F172A66;white-space:nowrap}
.hint{position:absolute;left:12px;bottom:12px;z-index:4;font-size:11px;color:#94A3B8;pointer-events:none}
.fallback{position:absolute;inset:0;display:none;align-items:center;justify-content:center;text-align:center;padding:20px;color:#64748B;font-size:13px}
@media (max-width:620px){.legend{display:none}.hint{display:none}.hub{min-width:0;padding:5px 8px}
 .hub .row{font-size:10.5px;gap:8px}.hub .row b{font-size:11px}.lbl{font-size:9.5px}.lbl.above{transform:translateY(-24px)}.lbl.below{transform:translateY(24px)}.lbl b{font-size:11px}.whatif{font-size:11px;white-space:normal;width:86%;text-align:center;border-radius:14px}}
</style></head><body><div id="wrap"></div><div class="tip" id="tip"></div>
<button class="pill" id="reset" type="button">Reset View</button>
<div class="legend"><div><i style="background:#059669"></i>confirmed inflows &amp; profit</div>
<div><i style="background:#2563EB"></i>delayed insurance / credit</div><div><i style="background:#D97706"></i>payroll, rent &amp; bills</div>
<div><i class="dash"></i>timing from your collection cycle</div></div>
<div class="hint">Drag to orbit · scroll or pinch to zoom · right-drag to pan · hover a node</div>
<div class="fallback" id="fallback">The 3D map needs WebGL. The verdict card and the cards beside it show the same figures.</div>
<script>setTimeout(()=>{if(!window.__cvmm){document.getElementById('fallback').style.display='flex'}},9000);</script>
<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
const D = __DATA__;
const COL = {emerald:new THREE.Color('#059669'), cobalt:new THREE.Color('#2563EB'), amber:new THREE.Color('#D97706'),
             navy:new THREE.Color('#0F172A'), slate:new THREE.Color('#CBD5E1')};
const wrap = document.getElementById('wrap'), tip = document.getElementById('tip');
const small = () => wrap.clientWidth < 620;
const renderer = new THREE.WebGLRenderer({antialias:true, alpha:true});
renderer.setPixelRatio(Math.min(devicePixelRatio, small() ? 1.5 : 2));
renderer.setSize(wrap.clientWidth, wrap.clientHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
wrap.appendChild(renderer.domElement);
const labels = new CSS2DRenderer();
labels.setSize(wrap.clientWidth, wrap.clientHeight);
Object.assign(labels.domElement.style, {position:'absolute', inset:'0', pointerEvents:'none'});
wrap.appendChild(labels.domElement);
const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0xF8FAFC, 40, 90);
const camera = new THREE.PerspectiveCamera(38, wrap.clientWidth / wrap.clientHeight, .1, 200);
const TARGET = new THREE.Vector3(0, 0, 0), HOME = new THREE.Vector3();
const vertical = wrap.clientWidth / wrap.clientHeight < .9;      // phones: money flows top → bottom
const DIR = (vertical ? new THREE.Vector3(0, 14, 7) : new THREE.Vector3(0, 10, 11)).normalize();
let BOX = [new THREE.Vector3(-10, -1, -4), new THREE.Vector3(10, 2, 4)];
function fits(d) {
  const save = camera.position.clone();
  camera.position.copy(DIR).multiplyScalar(d).add(TARGET); camera.lookAt(TARGET); camera.updateMatrixWorld();
  let ok = true;
  for (const x of [BOX[0].x, BOX[1].x]) for (const y of [BOX[0].y, BOX[1].y]) for (const z of [BOX[0].z, BOX[1].z]) {
    const p = new THREE.Vector3(x, y, z).project(camera);
    if (Math.abs(p.x) > .94 || Math.abs(p.y) > .86 || p.z > 1) ok = false;
  }
  camera.position.copy(save);
  return ok;
}
function fit() {   // the closest camera distance at which every node (and its label) is inside the frame
  let lo = 4, hi = 160;
  for (let i = 0; i < 24; i++) { const mid = (lo + hi) / 2; if (fits(mid)) hi = mid; else lo = mid; }
  HOME.copy(DIR).multiplyScalar(hi).add(TARGET);
}
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.copy(TARGET); controls.enableDamping = true; controls.dampingFactor = .08;
controls.minDistance = 6; controls.maxDistance = 70; controls.maxPolarAngle = Math.PI * .49; controls.screenSpacePanning = true;
scene.add(new THREE.HemisphereLight(0xFFFFFF, 0xE2E8F0, 2.2));
const key = new THREE.DirectionalLight(0xFFFFFF, 1.6); key.position.set(-6, 12, 8); scene.add(key);
const rim = new THREE.DirectionalLight(0xDBEAFE, .8); rim.position.set(8, 4, -10); scene.add(rim);

// floor: soft disc with a fine grid
const floor = new THREE.Mesh(new THREE.CircleGeometry(18, 96), new THREE.MeshStandardMaterial({color:0xF1F5F9, roughness:1}));
floor.rotation.x = -Math.PI / 2; floor.position.y = -1.2; scene.add(floor);
const grid = new THREE.PolarGridHelper(17, 12, 8, 96, 0xCBD5E1, 0xE2E8F0); grid.position.y = -1.19;
grid.material.transparent = true; grid.material.opacity = .55; scene.add(grid);

// ---- centre: the liquidity reservoir
const C = D.centre, hub = new THREE.Group(); scene.add(hub);
const toneCol = C.tone === 'act' ? COL.amber : C.tone === 'timing' ? COL.cobalt : COL.emerald;
const ring = new THREE.Mesh(new THREE.TorusGeometry(2.2, .16, 32, 160),
  new THREE.MeshStandardMaterial({color:toneCol, emissive:toneCol, emissiveIntensity:.35, roughness:.25, metalness:.2}));
ring.rotation.x = Math.PI / 2; hub.add(ring);
const halo = new THREE.Mesh(new THREE.TorusGeometry(2.2, .5, 16, 160),
  new THREE.MeshBasicMaterial({color:toneCol, transparent:true, opacity:.10, depthWrite:false}));
halo.rotation.x = Math.PI / 2; hub.add(halo);
const glass = new THREE.Mesh(new THREE.CylinderGeometry(2.0, 2.0, 2.4, 96, 1, true),
  new THREE.MeshPhysicalMaterial({color:0xFFFFFF, transmission:.6, roughness:.08, thickness:.4, transparent:true, opacity:.35, side:THREE.DoubleSide}));
glass.position.y = .2; hub.add(glass);
const scaleMax = Math.max(C.bank || 0, C.buffer || 0, Math.abs(C.low || 0), 1);
const level = h => -1.0 + 2.3 * Math.max(0, Math.min(1, h / scaleMax));
const liquid = new THREE.Mesh(new THREE.CylinderGeometry(1.93, 1.93, 1, 96),
  new THREE.MeshStandardMaterial({color:COL.emerald, transparent:true, opacity:.55, roughness:.2}));
const bankH = C.bank != null ? Math.max(.05, level(C.bank) + 1.0) : .05;
liquid.scale.y = bankH; liquid.position.y = -1.0 + bankH / 2; hub.add(liquid);
if (C.bank == null) liquid.material.color = COL.slate;
if (C.buffer != null) {
  const floorRing = new THREE.Mesh(new THREE.TorusGeometry(2.03, .05, 12, 160),
    new THREE.MeshStandardMaterial({color:COL.amber, emissive:COL.amber, emissiveIntensity:.4}));
  floorRing.rotation.x = Math.PI / 2; floorRing.position.y = level(C.buffer); hub.add(floorRing);
}
const hubDiv = document.createElement('div'); hubDiv.className = 'hub';
hubDiv.innerHTML = `<div class="k">Liquidity reservoir</div>
 <div class="row"><span>Bank balance</span><b>${C.bankText}</b></div>
 <div class="row"><span>${C.profitLabel}</span><b class="${(C.profit||0) < 0 ? 'am' : 'em'}">${C.profitText}</b></div>
 <div class="row"><span>Safety buffer floor</span><b class="am">${C.bufferText}</b></div>` +
 (C.low != null ? `<div class="row"><span>Lowest (${C.lowDay})</span><b>${C.lowText}</b></div>` : '');
if (!vertical) hubDiv.classList.add('under');   // wide screens: the card sits under the ring, clear of the paths
const hubBox = document.createElement('div'); hubBox.appendChild(hubDiv);
const hubLabel = new CSS2DObject(hubBox); hubLabel.position.set(0, vertical ? 3.4 : -1.2, vertical ? 0 : 3.4); hub.add(hubLabel);

// ---- nodes
const nodes = [], meshes = [];
// main axis: left → right on wide screens, top → bottom on phones; `lane` spreads nodes across it
const at = (main, lane) => vertical ? new THREE.Vector3(lane, 0, main) : new THREE.Vector3(main, 0, lane);
function place(list, side, outer = 0) {
  const n = list.length, gap = vertical ? 3.4 : 3.6, spread = gap * Math.max(n - 1, 0);
  const maxV = Math.max(...list.map(x => x.value), 1);
  list.forEach((d, i) => {
    const lane = n === 1 ? 0 : -spread / 2 + spread * i / (n - 1);
    const main = side * (7.2 + outer) + side * Math.abs(lane) * .08;
    const P = at(main, lane), x = P.x, z = P.z;
    const r = .45 + .75 * Math.sqrt(d.value / maxV);
    const col = COL[d.color] || COL.slate;
    const g = new THREE.Group(); g.position.set(x, 0, z); scene.add(g);
    const geo = d.margin ? new THREE.OctahedronGeometry(r * .9, 0) : new THREE.SphereGeometry(r, 48, 32);
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({color:col, emissive:col, emissiveIntensity:.18, roughness:.3, metalness:.1}));
    g.add(m);
    if (d.kind === 'assumption') {   // dashed orbit = timing that depends on the chosen cycle
      const pts = []; for (let k = 0; k <= 64; k++) { const a = k / 64 * Math.PI * 2; pts.push(new THREE.Vector3(Math.cos(a) * (r + .28), 0, Math.sin(a) * (r + .28))); }
      const dl = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({color:COL.cobalt, dashSize:.18, gapSize:.12}));
      dl.computeLineDistances(); g.add(dl);
    }
    const shadow = new THREE.Mesh(new THREE.CircleGeometry(r * 1.1, 32), new THREE.MeshBasicMaterial({color:0x0F172A, transparent:true, opacity:.06, depthWrite:false}));
    shadow.rotation.x = -Math.PI / 2; shadow.position.y = -1.18; g.add(shadow);
    const div = document.createElement('div'); div.className = 'lbl ' + d.kind;
    div.innerHTML = `<b>${d.text}</b>${d.label}`;
    // wide screens: each label sits on the outer side of its node, so stacked neighbours never overprint;
    // phones: above, staggered below for every other node in a row
    const below = vertical && i % 2 === 1 && n > 2;
    div.classList.add(vertical ? (below ? 'below' : 'above') : (side < 0 ? 'l' : 'r'));
    const box = document.createElement('div'); box.appendChild(div);   // the renderer owns the outer transform
    const lab = new CSS2DObject(box);
    if (vertical) lab.position.set(0, below ? -r - .1 : r + .1, 0); else lab.position.set(side * (r + .25), 0, 0);
    g.add(lab);
    // curved path to / from the reservoir
    const port = at(side * 2.3, lane * .25); port.y = .2;
    const a = side < 0 ? new THREE.Vector3(x, 0, z) : port, b = side < 0 ? port : new THREE.Vector3(x, 0, z);
    const mid = a.clone().lerp(b, .5); mid.y += 1.4 + Math.abs(lane) * .08;
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 64, .035 + .05 * Math.sqrt(d.value / maxV), 8),
      new THREE.MeshBasicMaterial({color:col, transparent:true, opacity:.28, depthWrite:false}));
    scene.add(tube);
    const node = {d, g, m, tube, curve, col, r, side, lift:0, parts:null, speed:.08 + .16 * Math.sqrt(d.value / maxV)};
    m.userData.node = node; nodes.push(node); meshes.push(m);
  });
}
place(D.left, -1);
place(D.right.filter(d => !d.margin), 1);
place(D.right.filter(d => d.margin), 1, D.right.some(d => !d.margin) ? 4.6 : 0);
const pad = vertical ? 1.6 : 4.6;   // room for the labels beside the outer nodes
BOX = [new THREE.Vector3(Math.min(-3, ...nodes.map(n => n.g.position.x - n.r - pad * 1.3)), -1.2,
                         Math.min(-3, ...nodes.map(n => n.g.position.z - n.r - .6))),
       new THREE.Vector3(Math.max(3, ...nodes.map(n => n.g.position.x + n.r + pad)), 2.4,
                         Math.max(3, ...nodes.map(n => n.g.position.z + n.r + .6)))];
TARGET.set((BOX[0].x + BOX[1].x) / 2, 0, (BOX[0].z + BOX[1].z) / 2); controls.target.copy(TARGET);
fit(); camera.position.copy(HOME);

// ---- particle streams: Revenue → Reservoir → Outflows
const W = D.whatIf, boost = W ? Math.max(.4, Math.min(2.2, 1 + W.lowChange / Math.max(scaleMax * .25, 1))) : 1;
const better = W && W.lowChange >= 0;
const dot = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d');
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(.45, 'rgba(255,255,255,.85)');
  g.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
for (const n of nodes) {
  const count = small() ? 14 : 26;
  const geo = new THREE.BufferGeometry(), pos = new Float32Array(count * 3), seeds = new Float32Array(count);
  for (let i = 0; i < count; i++) seeds[i] = Math.random();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  let col = n.col.clone();
  if (W) col = col.lerp(better ? COL.emerald : COL.amber, .45);
  const mat = new THREE.PointsMaterial({map:dot, color:col, size:small() ? .26 : .22, transparent:true, opacity:.95, depthWrite:false, sizeAttenuation:true});
  const pts = new THREE.Points(geo, mat); scene.add(pts);
  n.parts = {geo, pos, seeds, count};
}

// ---- hover: elevate the node, light its path, glassmorphic tooltip with exact figures
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2(); let hover = null;
function onMove(e) {
  const r = renderer.domElement.getBoundingClientRect();
  const p = e.touches ? e.touches[0] : e;
  mouse.x = (p.clientX - r.left) / r.width * 2 - 1; mouse.y = -(p.clientY - r.top) / r.height * 2 + 1;
  ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObjects(meshes, false)[0];
  hover = hit ? hit.object.userData.node : null;
  if (hover) {
    const d = hover.d, cls = d.color === 'emerald' ? 'em' : d.color === 'cobalt' ? 'co' : 'am';
    tip.innerHTML = `<div class="t">${d.label}</div><div class="n ${cls}">${d.text}</div><div>${d.detail}</div>` +
      `<span class="k ${d.kind}">${d.kind === 'assumption' ? 'Cycle timing assumption' : 'Confirmed file figure'}</span>` +
      (d.source ? `<div class="s">${d.source}</div>` : '');
    tip.style.display = 'block';
    const x = Math.min(p.clientX - r.left + 14, r.width - 280), y = Math.min(p.clientY - r.top + 14, r.height - 150);
    tip.style.left = Math.max(8, x) + 'px'; tip.style.top = Math.max(8, y) + 'px';
    renderer.domElement.style.cursor = 'pointer';
  } else { tip.style.display = 'none'; renderer.domElement.style.cursor = 'grab'; }
}
renderer.domElement.addEventListener('pointermove', onMove);
renderer.domElement.addEventListener('touchstart', onMove, {passive:true});
renderer.domElement.addEventListener('pointerleave', () => { hover = null; tip.style.display = 'none'; });

// ---- Reset View: glide back to the starting camera
let glide = 0; const from = new THREE.Vector3(), fromT = new THREE.Vector3();
document.getElementById('reset').addEventListener('click', () => { from.copy(camera.position); fromT.copy(controls.target); glide = 1e-6; });

if (W) { const w = document.createElement('div'); w.className = 'whatif';
  w.innerHTML = `<b class="${better ? 'em' : 'am'}">What-If:</b> ${W.text}`; document.body.appendChild(w); }

const clock = new THREE.Clock(); let visible = true;
new IntersectionObserver(es => { visible = es[0].isIntersecting; }).observe(wrap);
function frame() {
  requestAnimationFrame(frame);
  if (!visible) return;
  const t = clock.getElapsedTime();
  if (glide > 0) {
    glide = Math.min(1, glide + .035); const e = 1 - Math.pow(1 - glide, 3);
    camera.position.lerpVectors(from, HOME, e); controls.target.lerpVectors(fromT, TARGET, e);
    if (glide >= 1) glide = 0;
  }
  ring.rotation.z = t * .15; halo.material.opacity = .08 + .05 * Math.sin(t * 1.6);
  for (const n of nodes) {
    const on = hover === n;
    n.lift += ((on ? .6 : 0) - n.lift) * .12;
    n.g.position.y = n.lift + Math.sin(t * .9 + n.g.position.z) * .05;
    n.m.material.emissiveIntensity = on ? .55 : .18;
    n.tube.material.opacity = on ? .75 : (hover ? .12 : .28);
    const P = n.parts, sp = n.speed * boost;
    for (let i = 0; i < P.count; i++) {
      const u = (P.seeds[i] + t * sp) % 1, q = n.curve.getPoint(u);
      P.pos[i * 3] = q.x; P.pos[i * 3 + 1] = q.y + n.lift * (n.side < 0 ? (1 - u) : u); P.pos[i * 3 + 2] = q.z;
    }
    P.geo.attributes.position.needsUpdate = true;
  }
  controls.update();
  renderer.render(scene, camera); labels.render(scene, camera);
  window.__cvmm = true;
}
// screen positions of the nodes (used by the browser tests to hover them)
window.__cvmmPoints = () => nodes.map(n => { const p = n.g.getWorldPosition(new THREE.Vector3()).project(camera);
  return {id:n.d.id, x:(p.x + 1) / 2 * wrap.clientWidth, y:(1 - p.y) / 2 * wrap.clientHeight}; });
frame();
new ResizeObserver(() => {
  const w = wrap.clientWidth, h = wrap.clientHeight; if (!w || !h) return;
  camera.aspect = w / h; camera.updateProjectionMatrix(); renderer.setSize(w, h); labels.setSize(w, h);
  const before = HOME.clone(); fit(); if (camera.position.distanceTo(before) < .01) camera.position.copy(HOME);
}).observe(wrap);
</script></body></html>
"""


def render(desk, data: dict, scenario=None, height: int = 580) -> dict:
    payload = mind_data(desk, data, scenario)
    blob = json.dumps(payload).replace("</", "<\\/")
    components.html(SCRIPT.replace("__DATA__", blob), height=height)
    return payload
