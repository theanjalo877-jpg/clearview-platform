"""3D Cash Sculpture: one vivid bar per forecast day on a midnight-slate studio stage (Three.js r170, vendored).

Colour is decided here, in Python, from the same forecast as the chart, so the browser only draws it:
    healthy (at or above the buffer)   emerald  #10B981, glowing cap #34D399
    inflow surge (big money-in day)     cyan     #38BDF8
    below the safety buffer             amber    #F59E0B, gentle pulse
    below zero                          crimson  #EF4444, pulsing beacon
A deficit outranks below-buffer, which outranks a surge. HUD callouts (Lowest Cash, Peak Inflow, Buffer Floor)
are placed every frame so they never overlap. The frame is a static srcdoc page: no network, no cookies.
"""
from __future__ import annotations

import json

import streamlit.components.v1 as components

COLORS = {"healthy": "#10B981", "surge": "#38BDF8", "below": "#F59E0B", "deficit": "#EF4444"}
CAPS = {"healthy": "#34D399", "surge": "#7DD3FC", "below": "#FCD34D", "deficit": "#FCA5A5"}
SURGE_SHARE = 0.25   # a day whose money-in is at least this share of the biggest money-in day


def classify(balance: float, inflow: float, buffer: float | None, max_inflow: float) -> str:
    if balance < 0:
        return "deficit"
    if buffer is not None and balance < buffer:
        return "below"
    if inflow > 0 and max_inflow > 0 and inflow >= SURGE_SHARE * max_inflow:
        return "surge"
    return "healthy"


def sculpture_data(fc, compare=None) -> dict:
    buffer = None if fc.buffer is None else float(fc.buffer)
    inflows = [float(sum((e.amount for e in d.events if e.amount > 0), 0)) for d in fc.days]
    peak = max(inflows) if inflows else 0.0
    days = []
    for d, inflow in zip(fc.days, inflows):
        bal = float(d.balance)
        days.append({"label": d.day.strftime("%a %d %b"), "short": d.day.strftime("%d %b"), "balance": bal, "inflow": inflow,
                     "cat": classify(bal, inflow, buffer, peak),
                     "events": [f"{e.label} {'+' if e.amount > 0 else '−'}{fc.currency} {abs(e.amount):,.0f}" for e in d.events][:6]})
    low = min(range(len(days)), key=lambda i: (days[i]["balance"], i))
    return {"days": days, "buffer": buffer, "currency": fc.currency, "low": low,
            "peak": max(range(len(days)), key=lambda i: (inflows[i], -i)) if peak > 0 else None,
            "colors": COLORS, "caps": CAPS,
            "compare": [float(d.balance) for d in compare.days] if compare is not None else None}


SCRIPT = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<script type="importmap">{"imports":{"three":"./app/static/three/three.module.min.js","three/addons/":"./app/static/three/addons/"}}</script>
<style>
@font-face{font-family:Inter;src:url(app/static/fonts/inter.woff2) format('woff2');font-weight:100 900}
@font-face{font-family:Sora;src:url(app/static/fonts/sora.woff2) format('woff2');font-weight:100 800}
html,body{margin:0;height:100%;overflow:hidden;background:transparent;font-family:Inter,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
#wrap{position:absolute;inset:0;border-radius:22px;overflow:hidden;isolation:isolate;color:#E2E8F0;
  background:radial-gradient(90% 70% at 50% 10%,#1B2A4A 0%,transparent 60%),linear-gradient(165deg,#0B1120 0%,#131C31 100%);
  box-shadow:0 24px 60px -28px rgba(2,6,23,.7)}
canvas{display:block;outline:none;touch-action:none}
svg#hud{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:2}
#labels{position:absolute;inset:0;pointer-events:none;z-index:3}
.co{position:absolute;left:0;top:0;padding:8px 12px 9px;border-radius:14px;white-space:nowrap;will-change:transform;
  background:rgba(15,23,42,.86);box-shadow:0 0 0 1px rgba(148,163,184,.22),0 14px 30px -12px rgba(0,0,0,.7);
  -webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px)}
.co .t{font:700 11px/1.2 Inter,sans-serif;letter-spacing:.12em;text-transform:uppercase;display:flex;gap:6px;align-items:center}
.co .t i{width:9px;height:9px;border-radius:50%;display:inline-block;box-shadow:0 0 10px currentColor}
.co .v{font:650 24px/1.15 Sora,Inter,sans-serif;letter-spacing:-.02em;font-variant-numeric:tabular-nums;color:#fff;margin-top:3px}
.co .s{font:500 12px/1.3 Inter,sans-serif;color:#94A3B8;margin-top:2px}
.co.hide{opacity:0}
.co.alert{box-shadow:0 0 0 1px rgba(239,68,68,.6),0 0 26px -4px rgba(239,68,68,.6)}
#head{position:absolute;left:16px;top:14px;z-index:4;max-width:62%}
#head .k{font:700 11px/1 Inter,sans-serif;letter-spacing:.18em;text-transform:uppercase;color:#34D399}
#head .h{font:650 18px/1.25 Sora,Inter,sans-serif;color:#F8FAFC;margin-top:6px}
#legend{display:flex;flex-wrap:wrap;gap:6px 14px;margin-top:10px;font:600 12px/1.2 Inter,sans-serif;color:#CBD5E1}
#legend span{display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
#legend i{width:10px;height:10px;border-radius:3px;display:inline-block}
#ctl{position:absolute;right:14px;top:14px;z-index:5;display:flex;gap:6px}
#ctl button{font:600 12px/1 Inter,sans-serif;color:#E2E8F0;background:rgba(30,41,59,.85);border:0;border-radius:999px;padding:9px 13px;
  cursor:pointer;box-shadow:0 0 0 1px rgba(148,163,184,.25)}
#ctl button:hover{background:rgba(51,65,85,.95)}#ctl button:focus-visible{outline:2px solid #38BDF8;outline-offset:2px}
#tip{position:absolute;z-index:20;pointer-events:none;max-width:300px;padding:11px 13px;border-radius:14px;background:rgba(15,23,42,.95);
  box-shadow:0 0 0 1px rgba(148,163,184,.3),0 16px 36px -14px #000;font:500 12.5px/1.45 Inter,sans-serif;color:#CBD5E1;opacity:0;transition:opacity .15s}
#tip b{display:block;font:650 14px/1.3 Sora,Inter,sans-serif;color:#fff}
#fallback{position:absolute;inset:0;display:none;place-items:center;font:500 14px Inter,sans-serif;color:#94A3B8}
@media (max-width:640px){#head{max-width:calc(100% - 32px);top:56px}#head .h{font-size:15px}#legend{font-size:11px;gap:4px 10px}
  .co .v{font-size:18px}.co .s{display:none}.co{padding:6px 9px 7px}}
</style></head><body><div id="wrap" data-cv-sculpture="1">
<div id="head"><div class="k">Cash sculpture</div><div class="h" id="range"></div><div id="legend"></div></div>
<div id="ctl"><button id="pause" type="button">Pause motion</button><button id="reset" type="button">Reset view</button></div>
<svg id="hud" aria-hidden="true"></svg><div id="labels"></div><div id="tip"></div>
<div id="fallback">3D view unavailable in this browser: the Chart tab shows the same numbers.</div></div>
<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
const D = __DATA__;
const wrap = document.getElementById('wrap'), hud = document.getElementById('hud'), labels = document.getElementById('labels'), tip = document.getElementById('tip');
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const phone = () => wrap.clientWidth < 640;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = v => (v < 0 ? '−' : '') + D.currency + ' ' + Math.round(Math.abs(v)).toLocaleString('en-US');
const NAMES = {healthy:'Healthy (above buffer)', surge:'Inflow surge', below:'Below safety buffer', deficit:'Below zero'};
document.getElementById('range').textContent = `${D.days[0].short} → ${D.days[D.days.length - 1].short} · daily closing balance`;
document.getElementById('legend').innerHTML = ['healthy','surge','below','deficit'].map(k => `<span><i style="background:${D.colors[k]};box-shadow:0 0 8px ${D.colors[k]}"></i>${NAMES[k]}</span>`).join('')
  + (D.compare ? '<span><i style="background:transparent;box-shadow:inset 0 0 0 1.5px #E2E8F0"></i>Tested decision</span>' : '');

let renderer;
try { renderer = new THREE.WebGLRenderer({antialias:true, alpha:true, preserveDrawingBuffer:true}); }
catch (e) { document.getElementById('fallback').style.display = 'grid'; throw e; }
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2.5));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.NoToneMapping;
wrap.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0x0E1628, 30, 70);
const camera = new THREE.PerspectiveCamera(32, 1, .1, 300);
const controls = new OrbitControls(camera, renderer.domElement);
Object.assign(controls, {enableDamping:true, dampingFactor:.07, rotateSpeed:.7, zoomSpeed:.8, enablePan:false, minPolarAngle:.1, maxPolarAngle:1.52});

// Studio lighting: soft fill + two spotlights, so the colours read at full strength.
scene.add(new THREE.AmbientLight(0xffffff, .55));
scene.add(new THREE.HemisphereLight(0xBFDBFE, 0x0B1120, .9));
const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(-8, 14, 10); scene.add(key);
for (const [x, c] of [[-14, 0x60A5FA], [14, 0x34D399]]) { const s = new THREE.SpotLight(c, 60, 60, .6, .6, 1.4); s.position.set(x, 18, 8); scene.add(s); }

// Floor: glowing coordinate grid on the studio floor.
const grid = new THREE.GridHelper(80, 80, 0x38BDF8, 0x1E3A5F);
grid.material.transparent = true; grid.material.opacity = .55; scene.add(grid);
const glowTex = (() => { const c = document.createElement('canvas'); c.width = c.height = 256; const g = c.getContext('2d');
  const r = g.createRadialGradient(128,128,0,128,128,128); r.addColorStop(0,'rgba(56,189,248,.35)'); r.addColorStop(1,'rgba(56,189,248,0)');
  g.fillStyle = r; g.fillRect(0,0,256,256); return new THREE.CanvasTexture(c); })();

const n = D.days.length, GAP = .82, W = .58, x0 = -(n - 1) * GAP / 2;
const vals = D.days.map(d => d.balance).concat(D.compare || [], D.buffer != null ? [D.buffer] : []);
const span = Math.max(1, Math.max(0, ...vals) - Math.min(0, ...vals)), K = 6.2 / span;   // the whole balance range, top to bottom
// The studio floor sits at the lowest balance, so days below zero hang down from the zero line in plain view.
const minY = Math.min(0, ...D.days.map(d => d.balance * K)), FLOOR = minY < 0 ? minY - .35 : 0;
grid.position.y = FLOOR;
const floorGlow = new THREE.Mesh(new THREE.PlaneGeometry(n * GAP + 10, 14), new THREE.MeshBasicMaterial({map:glowTex, transparent:true, depthWrite:false}));
floorGlow.rotation.x = -Math.PI/2; floorGlow.position.y = FLOOR + .01; scene.add(floorGlow);
if (minY < 0) {
  const xa = x0 - 1.2, xb = x0 + (n - 1) * GAP + 1.2;
  const zero = new THREE.Mesh(new THREE.PlaneGeometry(xb - xa, 2.0), new THREE.MeshBasicMaterial({color:0xEF4444, transparent:true, opacity:.07, side:THREE.DoubleSide, depthWrite:false}));
  zero.rotation.x = -Math.PI/2; zero.position.set((xa + xb)/2, 0, 0); scene.add(zero);
  const zl = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(xa, 0, .9), new THREE.Vector3(xb, 0, .9)]),
    new THREE.LineDashedMaterial({color:0xF87171, dashSize:.2, gapSize:.12})); zl.computeLineDistances(); scene.add(zl);
}

const bars = [], pulsing = [], beacons = [];
const geo = new RoundedBoxGeometry(W, 1, W, 3, .05);
D.days.forEach((d, i) => {
  const col = new THREE.Color(D.colors[d.cat]);
  const mat = new THREE.MeshStandardMaterial({color:col, emissive:col, emissiveIntensity: d.cat === 'healthy' ? .32 : .4, metalness:.25, roughness:.3});
  const m = new THREE.Mesh(geo, mat);
  const h = Math.max(.06, Math.abs(d.balance) * K), down = d.balance < 0;
  m.userData = {d, i, h, down};
  m.position.x = x0 + i * GAP; scene.add(m); bars.push(m);
  const cap = new THREE.Mesh(new THREE.BoxGeometry(W * 1.02, .05, W * 1.02), new THREE.MeshBasicMaterial({color:D.caps[d.cat]}));
  scene.add(cap); m.userData.cap = cap;
  if (d.cat === 'below') pulsing.push(mat);
  if (d.cat === 'deficit') pulsing.push(mat);
  if (d.cat === 'deficit' && i === D.low) {   // one warning beacon, on the lowest day
    const ring = new THREE.Mesh(new THREE.RingGeometry(.42, .52, 48), new THREE.MeshBasicMaterial({color:0xEF4444, transparent:true, side:THREE.DoubleSide, depthWrite:false, blending:THREE.AdditiveBlending}));
    ring.rotation.x = -Math.PI/2; ring.position.set(m.position.x, .02, 0); ring.scale.setScalar(1.3); scene.add(ring);
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(.05, .05, 2.4, 12, 1, true), new THREE.MeshBasicMaterial({color:0xEF4444, transparent:true, opacity:.5, depthWrite:false, blending:THREE.AdditiveBlending}));
    beam.position.set(m.position.x, 1.25, 0); scene.add(beam);
    beacons.push({ring, beam, mat});
  }
});
if (D.compare) D.compare.forEach((b, i) => {
  if (Math.abs(b - D.days[i].balance) < 1) return;
  const h = Math.max(.06, Math.abs(b) * K);
  const g = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(W * 1.1, h, W * 1.1)), new THREE.LineBasicMaterial({color:0xE2E8F0, transparent:true, opacity:.6}));
  g.position.set(x0 + i * GAP, b < 0 ? -h/2 : h/2, 0); scene.add(g);
});
let bufAnchor = null;
if (D.buffer != null) {
  const y = D.buffer * K, xa = x0 - 1.4, xb = x0 + (n - 1) * GAP + 1.4;
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(xb - xa, 2.2), new THREE.MeshBasicMaterial({color:0xF59E0B, transparent:true, opacity:.10, side:THREE.DoubleSide, depthWrite:false}));
  plane.rotation.x = -Math.PI/2; plane.position.set((xa + xb)/2, y, 0); scene.add(plane);
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(xa, y, .9), new THREE.Vector3(xb, y, .9)]),
    new THREE.LineDashedMaterial({color:0xFBBF24, dashSize:.25, gapSize:.15})); line.computeLineDistances(); scene.add(line);
  bufAnchor = new THREE.Vector3(xb, y, .9);
}

// ---------- HUD callouts
const items = [];
const anchorOf = i => { const d = D.days[i]; return new THREE.Vector3(x0 + i * GAP, d.balance < 0 ? -Math.abs(d.balance) * K : Math.max(.06, d.balance * K), 0); };
const low = D.days[D.low];
items.push({id:'low', prio:0, down: low.balance < 0, anchor: anchorOf(D.low), color: D.colors[low.cat], title:'Lowest cash', value: money(low.balance), sub: low.label, alert: low.balance < 0});
if (D.peak != null) { const p = D.days[D.peak]; items.push({id:'peak', prio:1, down:false, anchor: anchorOf(D.peak), color: D.colors.surge, title:'Peak inflow', value: '+' + money(p.inflow), sub: p.label}); }
if (bufAnchor) items.push({id:'buffer', prio:2, down:false, anchor: bufAnchor, color:'#FBBF24', title:'Buffer floor line', value: money(D.buffer), sub:'Your safety buffer'});
items.forEach(it => { const el = document.createElement('div'); el.className = 'co' + (it.alert ? ' alert' : ''); el.dataset.id = it.id;
  el.innerHTML = `<div class="t" style="color:${it.color}"><i style="background:${it.color}"></i>${esc(it.title)}</div><div class="v">${esc(it.value)}</div><div class="s">${esc(it.sub)}</div>`;
  labels.appendChild(el); it.el = el; });
function measure() { items.forEach(it => { it.w = it.el.offsetWidth; it.h = it.el.offsetHeight; }); }
const v3 = new THREE.Vector3();
function project(p) { v3.copy(p).project(camera); return {x:(v3.x*.5+.5)*wrap.clientWidth, y:(-v3.y*.5+.5)*wrap.clientHeight, front: v3.z > -1 && v3.z < 1}; }
const hit = (a, b, g) => a.x < b.x + b.w + g && b.x < a.x + a.w + g && a.y < b.y + b.h + g && b.y < a.y + a.h + g;
function obstacles() { const base = wrap.getBoundingClientRect();
  return ['head','ctl'].map(id => document.getElementById(id)).map(e => { const r = e.getBoundingClientRect(); return {x:r.left - base.left, y:r.top - base.top, w:r.width, h:r.height}; }); }
function layout() {
  const Wd = wrap.clientWidth, Hd = wrap.clientHeight, M = 6, G = 8, obs = obstacles(), placed = [];
  let lines = '';
  for (const it of items.slice().sort((a, b) => a.prio - b.prio)) {
    const p = project(it.anchor); it.ax = p.x; it.ay = p.y;
    const cands = [];
    for (const dir of (it.down ? [1, -1] : [-1, 1])) for (let lvl = 0; lvl < 14; lvl++) for (const dx of [0, -.3, .3, -.6, .6, -.9, .9, -1.3, 1.3]) {
      const off = 22 + lvl * (it.h + G);
      cands.push({x: Math.max(M, Math.min(Wd - M - it.w, p.x - it.w/2 + dx * it.w)), y: dir < 0 ? p.y - off - it.h : p.y + off, w: it.w, h: it.h, key:`${dir}:${lvl}:${dx}`});
    }
    const ok = r => p.front && r.y >= M && r.y + r.h <= Hd - M && !placed.some(q => hit(r, q, G)) && !obs.some(q => hit(r, q, 4));
    let best = it.last && cands.find(r => r.key === it.last && ok(r));
    if (!best) best = cands.find(ok);
    if (!best) { it.vis = false; it.rect = null; it.el.classList.add('hide'); continue; }
    it.vis = true; it.last = best.key; it.rect = best; placed.push(best); it.el.classList.remove('hide');
    it.el.style.transform = `translate3d(${Math.round(best.x)}px,${Math.round(best.y)}px,0)`;
    const ex = Math.max(best.x + 10, Math.min(best.x + best.w - 10, p.x)), ey = best.y > p.y ? best.y : best.y + best.h;
    lines += `<line x1="${p.x.toFixed(1)}" y1="${p.y.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" stroke="${it.color}" stroke-width="1.4" stroke-opacity=".85"/>`
      + `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="#0B1120" stroke="${it.color}" stroke-width="2"/>`;
  }
  hud.innerHTML = lines;
}

// ---------- 3/4 isometric framing: the bars span ~85% of the stage width
scene.updateMatrixWorld(true);
const corners = [];
for (const x of [x0 - W/2, x0 + (n - 1) * GAP + W/2]) for (const y of [Math.min(0, ...D.days.map(d => d.balance * K)), Math.max(...D.days.map(d => Math.max(.06, d.balance * K)), D.buffer != null ? D.buffer * K : 0)]) for (const z of [-W/2, W/2]) corners.push(new THREE.Vector3(x, y, z));
const centre = new THREE.Box3().setFromPoints(corners).getCenter(new THREE.Vector3());
const HOME = {az: -.4, pol: 1.1};
function fit(az = HOME.az, pol = HOME.pol) {
  const Wd = wrap.clientWidth, Hd = wrap.clientHeight, padT = phone() ? 150 : 96, padB = 18;
  const dir = new THREE.Vector3(Math.sin(pol) * Math.sin(az), Math.cos(pol), Math.sin(pol) * Math.cos(az));
  const target = centre.clone(), right = new THREE.Vector3(), up = new THREE.Vector3();
  const place = d => { camera.position.copy(target).addScaledVector(dir, d); camera.lookAt(target); camera.updateMatrixWorld(); camera.updateProjectionMatrix(); };
  let hi = 300;
  for (let pass = 0; pass < 4; pass++) {   // fit, then re-centre the projected bars and fit again (perspective is asymmetric)
    let lo = 2; hi = 300;
    for (let k = 0; k < 30; k++) {
      const d = (lo + hi) / 2; place(d);
      const ps = corners.map(project), xs = ps.map(p => p.x);
      const ok = ps.every(p => p.front && p.y > padT && p.y < Hd - padB) && Math.max(...xs) - Math.min(...xs) <= Wd * .85
        && Math.min(...xs) > Wd * .05 && Math.max(...xs) < Wd * .95;
      if (ok) hi = d; else lo = d;
    }
    place(hi);
    const ps = corners.map(project), xs = ps.map(p => p.x), ys = ps.map(p => p.y);
    const offX = (Math.min(...xs) + Math.max(...xs)) / 2 - Wd / 2, offY = (Math.min(...ys) + Math.max(...ys)) / 2 - (padT + Hd - padB) / 2;
    const perPx = 2 * hi * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2) / Hd;
    right.setFromMatrixColumn(camera.matrixWorld, 0); up.setFromMatrixColumn(camera.matrixWorld, 1);
    target.addScaledVector(right, offX * perPx).addScaledVector(up, -offY * perPx);
  }
  controls.target.copy(target); place(hi);
  controls.minDistance = hi * .35; controls.maxDistance = hi * 3;
  controls.update(); base.setFromVector3(camera.position.clone().sub(target));
}
const base = new THREE.Spherical();
function resize() { const w = wrap.clientWidth, h = wrap.clientHeight; renderer.setSize(w, h, false);
  renderer.domElement.style.width = w + 'px'; renderer.domElement.style.height = h + 'px';
  camera.aspect = w / h; camera.fov = phone() ? 44 : 32; camera.updateProjectionMatrix(); measure(); fit(); }

// ---------- motion: rise-in, gentle breathing while idle, pulses
let t0 = performance.now(), paused = reduce, idleAt = 0, grabbing = false;
controls.addEventListener('start', () => { grabbing = true; });
controls.addEventListener('end', () => { grabbing = false; idleAt = performance.now() + 5000; base.setFromVector3(camera.position.clone().sub(controls.target)); });
document.getElementById('pause').onclick = e => { paused = !paused; e.target.textContent = paused ? 'Resume motion' : 'Pause motion'; base.setFromVector3(camera.position.clone().sub(controls.target)); };
document.getElementById('reset').onclick = () => { fit(); idleAt = 0; };
function grow(k) { bars.forEach(m => { const u = m.userData, e = 1 - Math.pow(1 - Math.min(1, Math.max(0, k * 1.6 - u.i / n * .6)), 3);
  const h = Math.max(.001, u.h * e); m.scale.y = h; m.position.y = u.down ? -h/2 : h/2; u.cap.position.set(m.position.x, u.down ? -h - .03 : h + .03, 0); }); }

const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
renderer.domElement.addEventListener('pointermove', e => {
  const r = renderer.domElement.getBoundingClientRect(); mouse.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
  ray.setFromCamera(mouse, camera); const h = ray.intersectObjects(bars)[0];
  if (!h) { tip.style.opacity = 0; return; }
  const d = h.object.userData.d, c = D.compare ? D.compare[h.object.userData.i] : null;
  tip.innerHTML = `<b>${esc(d.label)} · ${esc(money(d.balance))}</b><span style="color:${D.colors[d.cat]};font-weight:700">${esc(NAMES[d.cat])}</span>`
    + (c != null && Math.abs(c - d.balance) >= 1 ? `<div>With tested decision: ${esc(money(c))}</div>` : '')
    + (d.events.length ? '<div style="margin-top:4px">' + d.events.map(esc).join('<br>') + '</div>' : '');
  tip.style.left = Math.max(8, Math.min(e.clientX - r.left + 16, r.width - 310)) + 'px'; tip.style.top = Math.max(8, Math.min(e.clientY - r.top + 14, r.height - tip.offsetHeight - 8)) + 'px'; tip.style.opacity = 1;
});
renderer.domElement.addEventListener('pointerleave', () => tip.style.opacity = 0);

let visible = true; new IntersectionObserver(es => { visible = es[0].isIntersecting; }).observe(wrap);
new ResizeObserver(() => resize()).observe(wrap);
const sph = new THREE.Spherical();
function tick(now) {
  requestAnimationFrame(tick);
  if (!visible) return;
  const t = now / 1000;
  grow(reduce ? 1 : Math.min(1, (now - t0) / 1200));
  if (!paused && !grabbing && now > idleAt) {
    sph.copy(base); sph.theta += .09 * Math.sin(t * .32); sph.phi += .025 * Math.sin(t * .47);
    camera.position.copy(controls.target).add(new THREE.Vector3().setFromSpherical(sph));
  }
  const pulse = reduce ? .5 : .5 + .5 * Math.sin(t * 3.2);
  pulsing.forEach(m => m.emissiveIntensity = .3 + .35 * pulse);
  beacons.forEach(b => { const s = reduce ? 0 : (t * .8) % 1; b.ring.scale.setScalar(1 + s * 1.6); b.ring.material.opacity = .9 * (1 - s);
    b.beam.material.opacity = .25 + .45 * pulse; b.mat.emissiveIntensity = .35 + .4 * pulse; });
  controls.update();
  renderer.render(scene, camera);
  layout();
}
resize();
document.fonts && document.fonts.ready.then(measure);
requestAnimationFrame(tick);

// ---------- read-only hooks for automated checks
window.__cvSculpture = {
  callouts: () => items.map(it => ({id: it.id, visible: !!it.vis, rect: it.rect && {x: it.rect.x, y: it.rect.y, w: it.rect.w, h: it.rect.h}})),
  freeze() { paused = true; t0 = -1e9; grow(1); controls.update(); renderer.render(scene, camera); layout(); },
  view(az, pol, zoom = 1) { fit(); const d = camera.position.distanceTo(controls.target) * zoom; const c = controls.target;
    camera.position.set(c.x + d * Math.sin(pol) * Math.sin(az), c.y + d * Math.cos(pol), c.z + d * Math.sin(pol) * Math.cos(az));
    camera.lookAt(c); controls.update(); renderer.render(scene, camera); layout(); },
  reset() { fit(); renderer.render(scene, camera); layout(); },
  span() { const xs = corners.map(project).map(p => p.x); return (Math.max(...xs) - Math.min(...xs)) / wrap.clientWidth; },
  dpr: () => renderer.getPixelRatio(),
  counts: () => D.days.reduce((a, d) => (a[d.cat] = (a[d.cat] || 0) + 1, a), {}),
  pixelStats() {
    const src = renderer.domElement, w = 480, h = Math.round(src.height / src.width * 480);
    const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d');
    g.fillStyle = '#0F172A'; g.fillRect(0, 0, w, h); g.drawImage(src, 0, 0, w, h);
    const px = g.getImageData(0, 0, w, h).data, out = {emerald:0, cyan:0, amber:0, crimson:0, paleGrey:0, total:w * h};
    for (let i = 0; i < px.length; i += 4) {
      const r = px[i] / 255, gg = px[i+1] / 255, b = px[i+2] / 255, mx = Math.max(r, gg, b), mn = Math.min(r, gg, b), s = mx ? (mx - mn) / mx : 0;
      if (s < .12 && mx > .7) { out.paleGrey++; continue; }
      if (s < .45 || mx < .35) continue;
      let hdeg = mx === r ? 60 * (((gg - b) / (mx - mn)) % 6) : mx === gg ? 60 * ((b - r) / (mx - mn) + 2) : 60 * ((r - gg) / (mx - mn) + 4);
      if (hdeg < 0) hdeg += 360;
      if (hdeg >= 140 && hdeg < 172) out.emerald++; else if (hdeg >= 185 && hdeg < 210) out.cyan++;
      else if (hdeg >= 28 && hdeg < 50) out.amber++; else if (hdeg >= 345 || hdeg < 10) out.crimson++;
    }
    return out;
  },
  data: D,
};
</script></body></html>"""


def render(fc, compare=None, height: int = 560) -> dict:
    d = sculpture_data(fc, compare)
    components.html(SCRIPT.replace("__DATA__", json.dumps(d).replace("</", "<\\/")), height=height)
    return d
