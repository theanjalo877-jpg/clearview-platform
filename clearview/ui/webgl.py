"""Advanced WebGL graphics (Three.js r170): bloom, physical materials, particle money-flows, labels.

Every scene shares one kit: obsidian #07080A stage, emerald-teal #14B8A6 and burnished-copper #C87D4B,
ACES tone mapping, a soft studio environment for reflections, Unreal bloom, damped orbit controls,
click-to-activate scroll zoom (so the page still scrolls), pause when off-screen, reduced-motion support
and a plain-text fallback when WebGL or the CDN is unavailable. The numbers drawn are the same ones
shown in the cards and tables; nothing here calculates anything.
"""
from __future__ import annotations

import json

import streamlit.components.v1 as components

CDN = "https://cdn.jsdelivr.net/npm/three@0.170.0/"

HEAD = """<!doctype html><html><head><meta charset="utf-8">
<script type="importmap">{"imports":{"three":"%sbuild/three.module.js","three/addons/":"%sexamples/jsm/"}}</script>
<style>
html,body{margin:0;height:100%%;background:#07080A;overflow:hidden;font-family:ui-sans-serif,system-ui,sans-serif;color:#E8EEF0}
canvas{display:block}
#wrap{position:absolute;inset:0}
.tip{position:absolute;pointer-events:none;background:#0d1114f0;border:1px solid #1f4d48;color:#E8EEF0;font-size:12px;
 padding:8px 10px;border-radius:10px;display:none;max-width:280px;line-height:1.5;box-shadow:0 8px 30px #000a;z-index:5}
.tip b{color:#5EEAD4}.tip .cu{color:#E3A47A}
.lbl{color:#93A1A8;font-size:10.5px;letter-spacing:.04em;white-space:nowrap;text-shadow:0 1px 6px #000}
.lbl.big{color:#F3C8A6;font-size:12px;font-weight:700;background:#140d08cc;border:1px solid #C87D4B88;border-radius:8px;padding:3px 8px}
.lbl.teal{color:#99F6E4;font-size:12px;font-weight:700;background:#06201dcc;border:1px solid #14B8A688;border-radius:8px;padding:3px 8px}
.legend{position:absolute;right:14px;top:12px;font-size:11.5px;color:#93A1A8;text-align:right;line-height:1.8;z-index:4;pointer-events:none}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin:0 6px -1px 0;vertical-align:baseline}
.hint{position:absolute;left:14px;bottom:10px;font-size:11.5px;color:#6b7a80;z-index:4;pointer-events:none;transition:opacity .4s}
.gate{position:absolute;inset:0;display:flex;align-items:flex-end;justify-content:center;padding-bottom:40px;cursor:pointer;z-index:6;
 background:linear-gradient(transparent 62%%,#07080Aaa)}
.gate span{border:1px solid #14B8A6;border-radius:999px;padding:7px 15px;background:#07080Add;font-size:13px;color:#CCFBF1;
 box-shadow:0 0 24px #14B8A644}
.fallback{position:absolute;inset:0;display:none;align-items:center;justify-content:center;color:#93A1A8;font-size:13px;text-align:center;padding:20px}
</style></head><body><div id="wrap"></div><div class="tip" id="tip"></div>
<div class="fallback" id="fallback">3D view unavailable on this device. The chart and tables show the same numbers.</div>
<script>setTimeout(()=>{if(!window.__cv3d){document.getElementById('fallback').style.display='flex';
 const g=document.querySelector('.gate'); if(g) g.style.display='none';}},9000);</script>
""" % (CDN, CDN)

KIT = r"""
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

const TEAL = new THREE.Color('#14B8A6'), COPPER = new THREE.Color('#C87D4B'), OBS = new THREE.Color('#07080A');
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const wrap = document.getElementById('wrap'), tip = document.getElementById('tip');

function stage({fov=38, bloom=.62, fog=[30,80], controls=true, gate=true}={}) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({antialias:true, powerPreference:'high-performance'}); }
  catch(e) { document.getElementById('fallback').style.display='flex'; throw e; }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  wrap.appendChild(renderer.domElement);
  const labels = new CSS2DRenderer(); labels.domElement.style.cssText='position:absolute;inset:0;pointer-events:none';
  wrap.appendChild(labels.domElement);
  const scene = new THREE.Scene(); scene.background = OBS.clone(); scene.fog = new THREE.Fog(OBS, fog[0], fog[1]);
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = pm.fromScene(new RoomEnvironment(), .04).texture; scene.environmentIntensity = .35;
  const camera = new THREE.PerspectiveCamera(fov, 1, .1, 300);
  scene.add(new THREE.HemisphereLight(0x9ff5ea, 0x1a0f08, .35));
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(10, 18, 12); scene.add(key);
  const rim = new THREE.DirectionalLight(0xC87D4B, .9); rim.position.set(-14, 8, -10); scene.add(rim);
  const fill = new THREE.DirectionalLight(0x14B8A6, .6); fill.position.set(14, 4, 8); scene.add(fill);
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloomPass = new UnrealBloomPass(new THREE.Vector2(256, 256), bloom, .7, .18);
  composer.addPass(bloomPass); composer.addPass(new OutputPass());
  let orbit = null;
  if (controls) {
    orbit = new OrbitControls(camera, renderer.domElement);
    Object.assign(orbit, {enableDamping:true, dampingFactor:.07, enablePan:false, enableZoom:false,
      autoRotate:!reduced, autoRotateSpeed:.45, maxPolarAngle:Math.PI*.47, minPolarAngle:.15, minDistance:7, maxDistance:70});
    orbit.addEventListener('start', ()=>{ orbit.autoRotate=false; const h=document.querySelector('.hint'); if(h) h.style.opacity=0; });
  }
  if (gate && controls) {
    const g = document.createElement('div'); g.className='gate'; g.innerHTML='<span>Click to explore · drag to orbit · scroll to zoom</span>';
    document.body.appendChild(g);
    g.onclick = () => { g.style.display='none'; orbit.enableZoom = true; };
    document.addEventListener('mouseleave', () => { g.style.display='flex'; orbit.enableZoom=false; tip.style.display='none'; });
  }
  function resize(){ const w=innerWidth, h=innerHeight; renderer.setSize(w,h); labels.setSize(w,h); composer.setSize(w,h);
    bloomPass.resolution.set(w,h); camera.aspect=w/h; camera.updateProjectionMatrix(); }
  addEventListener('resize', resize); resize();
  let visible = true;
  new IntersectionObserver(e => { visible = e[0].isIntersecting; }).observe(renderer.domElement);
  const clock = new THREE.Clock();
  function loop(tick) {
    const step = () => { requestAnimationFrame(step); if (!visible || document.hidden) return;
      const t = clock.getElapsedTime(); tick(t); if (orbit) orbit.update(); composer.render(); labels.render(scene, camera); };
    requestAnimationFrame(step); window.__cv3d = true;
  }
  function picker(objects, html) {
    const ray = new THREE.Raycaster(), m = new THREE.Vector2();
    renderer.domElement.addEventListener('pointermove', e => {
      const r = renderer.domElement.getBoundingClientRect();
      m.set((e.clientX-r.left)/r.width*2-1, -(e.clientY-r.top)/r.height*2+1); ray.setFromCamera(m, camera);
      const hit = ray.intersectObjects(objects, false)[0];
      if (hit && hit.object.userData.tip !== undefined) {
        tip.innerHTML = html(hit.object.userData); tip.style.display='block';
        const x = Math.min(e.clientX-r.left+16, r.width-290); tip.style.left=x+'px'; tip.style.top=(e.clientY-r.top+12)+'px';
        renderer.domElement.style.cursor='pointer';
      } else { tip.style.display='none'; renderer.domElement.style.cursor='grab'; }
    });
  }
  function label(text, cls, pos) { const d=document.createElement('div'); d.className='lbl '+(cls||''); d.textContent=text;
    const o=new CSS2DObject(d); o.position.copy(pos); scene.add(o); return o; }
  return {THREE, scene, camera, renderer, orbit, loop, picker, label, bloomPass};
}

function dotTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  const grd = g.createRadialGradient(32,32,0,32,32,32);
  grd.addColorStop(0,'rgba(255,255,255,1)'); grd.addColorStop(.25,'rgba(255,255,255,.85)'); grd.addColorStop(1,'rgba(255,255,255,0)');
  g.fillStyle = grd; g.fillRect(0,0,64,64); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

function floorDisc(scene, radius) {
  const disc = new THREE.Mesh(new THREE.CircleGeometry(radius, 96),
    new THREE.MeshStandardMaterial({color:0x0b0e11, metalness:.55, roughness:.55}));
  disc.rotation.x = -Math.PI/2; scene.add(disc);
  const ringMat = new THREE.MeshBasicMaterial({color:TEAL, transparent:true, opacity:.10});
  for (let r = 3; r < radius; r += 3) {
    const ring = new THREE.Mesh(new THREE.RingGeometry(r-.012, r+.012, 128), ringMat);
    ring.rotation.x = -Math.PI/2; ring.position.y = .002; scene.add(ring);
  }
  return disc;
}

const fmt = v => Math.round(v).toLocaleString('en-GB');
const esc = s => String(s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
"""

CASH = r"""
const D = __DATA__;
const S = stage({fov:36, bloom:.7});
const {scene, camera, label} = S;
const n = D.days.length, gap = .78, x0 = -(n-1)*gap/2;
const all = D.days.map(d=>d.balance).concat(D.compare ? D.compare.map(d=>d.balance) : []);
const top = Math.max(...all, D.buffer ?? 0, 1), bottom = Math.min(0, ...all);
const H = 10, Y = v => (v - bottom) / (top - bottom) * H;
floorDisc(scene, 26);

// Columns: clear-coated glass-metal with glowing caps.
const cols = [], hits = [];
const geo = new RoundedBoxGeometry(.5, 1, .5, 3, .06);
D.days.forEach((d, i) => {
  const below = D.buffer !== null && d.balance < D.buffer;
  const c = below ? COPPER : TEAL;
  const mat = new THREE.MeshPhysicalMaterial({color:c.clone().multiplyScalar(.55), metalness:.55, roughness:.18,
    clearcoat:1, clearcoatRoughness:.12, emissive:c, emissiveIntensity: below ? .22 : .08, transmission:0});
  const m = new THREE.Mesh(geo, mat); m.position.x = x0 + i*gap; m.scale.y = .001;
  m.userData = {tip:true, h:Math.max(.05, Y(d.balance)), d, below};
  const cap = new THREE.Mesh(new THREE.BoxGeometry(.52, .04, .52), new THREE.MeshBasicMaterial({color:c.clone().multiplyScalar(below?2.2:1.8)}));
  m.userData.cap = cap; scene.add(m); scene.add(cap); cols.push(m); hits.push(m);
});
if (D.buffer !== null) {
  // Shimmering buffer plane (shader): copper scan lines drifting across a translucent sheet.
  const w = n*gap + 2.4;
  const mat = new THREE.ShaderMaterial({transparent:true, depthWrite:false, side:THREE.DoubleSide,
    uniforms:{t:{value:0}, c:{value:COPPER}},
    vertexShader:'varying vec2 v; void main(){ v=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader:`uniform float t; uniform vec3 c; varying vec2 v;
      void main(){ float edge = smoothstep(.0,.04,v.y)*smoothstep(1.,.96,v.y)*smoothstep(0.,.02,v.x)*smoothstep(1.,.98,v.x);
        float lines = .5+.5*sin((v.x*60.-t*2.2));
        float a = (.07 + .10*pow(lines,6.)) * edge; gl_FragColor = vec4(c*1.4, a); }`});
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(w, 4.2), mat); plane.rotation.x = -Math.PI/2; plane.position.y = Y(D.buffer);
  scene.add(plane); S.bufferMat = mat;
  const edge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(w, 4.2)),
    new THREE.LineBasicMaterial({color:COPPER.clone().multiplyScalar(1.6)}));
  edge.rotation.x = -Math.PI/2; edge.position.y = Y(D.buffer); scene.add(edge);
  label(`Your buffer ${D.currency} ${fmt(D.buffer)}`, 'big', new THREE.Vector3(x0 + n*gap + 1.6, Y(D.buffer) + .3, 0));
}

// Balance ribbon: a glowing tube through the column tops (scenario as a copper tube).
function ribbon(series, color, radius) {
  const pts = series.map((d, i) => new THREE.Vector3(x0 + i*gap, Y(d.balance) + .12, 0));
  const curve = new THREE.CatmullRomCurve3(pts, false, 'catmullrom', .2);
  const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, n*8, radius, 8, false),
    new THREE.MeshBasicMaterial({color: color.clone().multiplyScalar(1.7), transparent:true, opacity:.95}));
  tube.userData.total = tube.geometry.index.count; tube.geometry.setDrawRange(0, 0); scene.add(tube); return tube;
}
const base = ribbon(D.days, TEAL, .045);
const scen = D.compare ? ribbon(D.compare, COPPER, .05) : null;
if (D.compare) {
  // Ghost columns where the tested decision changes the balance.
  D.compare.forEach((d, i) => {
    if (Math.abs(d.balance - D.days[i].balance) < 1) return;
    const g = new THREE.Mesh(new THREE.BoxGeometry(.56, Math.max(.05, Y(d.balance)), .56),
      new THREE.MeshBasicMaterial({color:COPPER, wireframe:true, transparent:true, opacity:.35}));
    g.position.set(x0 + i*gap, Y(d.balance)/2, 0); scene.add(g);
  });
}

// Money flows: teal motes rise into columns (money in), copper motes fall out (money out).
const flows = [];
D.days.forEach((d, i) => {
  d.ins.forEach(a => flows.push({i, a, dir: 1})); d.outs.forEach(a => flows.push({i, a, dir:-1}));
});
const per = 26, count = flows.length * per;
const pos = new Float32Array(count*3), col = new Float32Array(count*3), seed = new Float32Array(count);
flows.forEach((f, k) => { for (let j = 0; j < per; j++) { const q = k*per + j; seed[q] = Math.random();
  const c = f.dir > 0 ? TEAL : COPPER; col.set([c.r*1.6, c.g*1.6, c.b*1.6], q*3); } });
const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.BufferAttribute(pos, 3));
pg.setAttribute('color', new THREE.BufferAttribute(col, 3));
const motes = new THREE.Points(pg, new THREE.PointsMaterial({size:.16, map:dotTexture(), vertexColors:true, transparent:true,
  depthWrite:false, blending:THREE.AdditiveBlending, sizeAttenuation:true}));
scene.add(motes);

// Labels: dates every 5 days, lowest point.
D.days.forEach((d, i) => { if (i % 5 === 0 || i === n-1) label(d.short, '', new THREE.Vector3(x0 + i*gap, -.15, .9)); });
const lowI = D.days.reduce((b, d, i) => d.balance < D.days[b].balance ? i : b, 0);
label(`Lowest ${D.currency} ${fmt(D.days[lowI].balance)} · ${D.days[lowI].short}`, D.days[lowI].balance < (D.buffer ?? -Infinity) ? 'big' : 'teal',
  new THREE.Vector3(x0 + lowI*gap, Y(D.days[lowI].balance) + 1.1, 0));

S.picker(hits, u => {
  const d = u.d; const s = D.compare ? D.compare[D.days.indexOf(d)] : null;
  return `<b>${esc(d.label)}</b><br>Balance ${D.currency} ${fmt(d.balance)}` +
    (s && Math.abs(s.balance-d.balance) >= 1 ? `<br><span class="cu">With tested decision ${D.currency} ${fmt(s.balance)}</span>` : '') +
    (u.below ? '<br><span class="cu">Below your buffer</span>' : '') +
    (d.events.length ? '<br>' + d.events.slice(0, 6).map(esc).join('<br>') : '');
});

const R = Math.max(24, n*gap*1.3);
camera.position.set(-R*.5, H*1.1, R*1.0); S.orbit.target.set(0, H*.32, 0);
const ease = t => 1 - Math.pow(1 - t, 3);
S.loop(t => {
  const k = reduced ? 1 : Math.min(1, t / 1.8);
  cols.forEach((c, i) => {
    const e = ease(Math.min(1, Math.max(0, k*1.7 - i/n*.7)));
    c.scale.y = Math.max(.001, c.userData.h * e); c.position.y = c.scale.y/2;
    c.userData.cap.position.set(c.position.x, c.scale.y + .02, 0);
    if (c.userData.below && !reduced) c.material.emissiveIntensity = .18 + .12*Math.sin(t*3 + i*.3);
  });
  const f = reduced ? 1 : ease(Math.min(1, Math.max(0, (t-.6)/1.6)));
  [base, scen].forEach(tb => { if (tb) tb.geometry.setDrawRange(0, Math.floor(f * tb.userData.total / 6) * 6); });
  if (S.bufferMat) S.bufferMat.uniforms.t.value = t;
  const p = motes.geometry.attributes.position.array;
  flows.forEach((f, k) => {
    const x = x0 + f.i*gap, h = cols[f.i].scale.y, span = 2.2 + Math.min(3, f.a / top * 12);
    for (let j = 0; j < per; j++) {
      const q = k*per + j, s = seed[q], ph = ((reduced ? s : t*.35 + s) % 1);
      const ang = s*6.283 + t*.8, rad = .18 + .25*(1-ph);
      const y = f.dir > 0 ? h + span*(1-ph) : h - Math.min(h, span)*ph;
      p.set([x + Math.cos(ang)*rad, Math.max(.05, y), Math.sin(ang)*rad + (f.dir>0 ? .0 : .0)], q*3);
    }
  });
  motes.geometry.attributes.position.needsUpdate = true;
});
"""

CROWN = r"""
const D = __DATA__;
const S = stage({fov:40, bloom:.75, fog:[24,60]});
const {scene, camera, label} = S;
floorDisc(scene, 18);
const maxM = Math.max(D.floor * 1.6, ...D.jobs.map(j => j.margin), 1), H = 7.5, Y = m => Math.max(.12, m / maxM * H);
const R = 5.4, hits = [], shards = [];
D.jobs.forEach((j, i) => {
  const a = i / D.jobs.length * Math.PI * 2, below = j.margin < D.floor, c = below ? COPPER : TEAL;
  const thick = .3 + Math.min(.5, j.revenue / D.maxRevenue * .5);
  const geo = new THREE.CylinderGeometry(0, thick, 1, 5, 1); geo.translate(0, .5, 0);
  const m = new THREE.Mesh(geo, new THREE.MeshPhysicalMaterial({color:c.clone().multiplyScalar(.6), metalness:.3, roughness:.08,
    clearcoat:1, clearcoatRoughness:.05, iridescence:.35, emissive:c, emissiveIntensity: below ? .35 : .14, flatShading:true}));
  m.position.set(Math.cos(a)*R, 0, Math.sin(a)*R); m.rotation.y = -a; m.scale.y = .001;
  m.userData = {tip:true, j, h:Y(j.margin), below, a}; scene.add(m); hits.push(m); shards.push(m);
  const tipGlow = new THREE.Mesh(new THREE.SphereGeometry(.07, 12, 8), new THREE.MeshBasicMaterial({color:c.clone().multiplyScalar(2)}));
  m.userData.glow = tipGlow; scene.add(tipGlow);
});
// Floor ring at the margin floor; central glass core filled to the overall margin.
const floorRing = new THREE.Mesh(new THREE.TorusGeometry(R, .035, 12, 160), new THREE.MeshBasicMaterial({color:COPPER.clone().multiplyScalar(1.8)}));
floorRing.rotation.x = Math.PI/2; floorRing.position.y = Y(D.floor); scene.add(floorRing);
label(`Margin floor ${D.floor}%`, 'big', new THREE.Vector3(R + .4, Y(D.floor) + .3, 0));
const shell = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, H, 64, 1, true),
  new THREE.MeshPhysicalMaterial({color:0x0e1416, metalness:0, roughness:.05, transmission:.9, thickness:.6, transparent:true, opacity:.35, side:THREE.DoubleSide}));
shell.position.y = H/2; scene.add(shell);
const overall = D.overall ?? 0, ok = overall >= D.floor;
const liquid = new THREE.Mesh(new THREE.CylinderGeometry(.9, .9, 1, 64), new THREE.MeshPhysicalMaterial({color:(ok?TEAL:COPPER).clone().multiplyScalar(.7),
  emissive: ok?TEAL:COPPER, emissiveIntensity:.35, roughness:.2, metalness:.1, clearcoat:1}));
scene.add(liquid);
label(D.overall === null ? 'No usable jobs' : `Overall ${overall}%`, ok ? 'teal' : 'big', new THREE.Vector3(0, Y(overall) + .6, 0));
S.picker(hits, u => `<b>${esc(u.j.ref)}</b> · ${esc(u.j.category || '')}<br>Margin <b>${u.j.margin}%</b> (computed)` +
  (u.j.typed !== null ? `<br>Typed in sheet: ${u.j.typed}%` : '') +
  `<br>Revenue ${fmt(u.j.revenue)} · Cost ${fmt(u.j.cost)}` + (u.below ? `<br><span class="cu">Below your ${D.floor}% floor</span>` : '') +
  `<br><span style="color:#93A1A8">${esc(u.j.source)} · row ${u.j.row}</span>`);
camera.position.set(11, 7.5, 14.5); S.orbit.target.set(0, H*.3, 0); S.orbit.autoRotateSpeed = .8;
const ease = t => 1 - Math.pow(1 - t, 3);
S.loop(t => {
  const k = reduced ? 1 : Math.min(1, t / 1.6);
  shards.forEach((m, i) => { const e = ease(Math.min(1, Math.max(0, k*1.6 - i/shards.length*.6)));
    m.scale.y = Math.max(.001, m.userData.h * e);
    const bob = reduced ? 0 : Math.sin(t*1.2 + i)*.04; m.position.y = bob;
    m.userData.glow.position.set(m.position.x, m.scale.y + bob + .05, m.position.z);
    if (m.userData.below && !reduced) m.material.emissiveIntensity = .3 + .15*Math.sin(t*3 + i); });
  const lv = Y(overall) * ease(Math.min(1, k*1.2)); liquid.scale.y = Math.max(.001, lv); liquid.position.y = lv/2;
  floorRing.material.color.copy(COPPER).multiplyScalar(1.6 + (reduced ? 0 : .4*Math.sin(t*2)));
});
"""

HERO = r"""
const D = __DATA__;
const S = stage({fov:42, bloom:.8, fog:[18,48], controls:false, gate:false});
const {scene, camera} = S;
// Particles start as six scattered 'spreadsheet' tiles and assemble into one 30-day decision desk.
const tiles = 6, rows = 12, colsN = 16, per = rows*colsN, N = tiles*per;
const from = new Float32Array(N*3), to = new Float32Array(N*3), pos = new Float32Array(N*3), col = new Float32Array(N*3), sd = new Float32Array(N);
const days = D.bars.length, bw = .42;
for (let t = 0; t < tiles; t++) {
  const cx = (Math.random()-.5)*17, cy = (Math.random()-.2)*7, cz = (Math.random()-.5)*9 - 2, rot = (Math.random()-.5)*1.4, tilt=(Math.random()-.5)*.8;
  for (let r = 0; r < rows; r++) for (let c = 0; c < colsN; c++) {
    const q = t*per + r*colsN + c, lx = (c - colsN/2)*.24, ly = (r - rows/2)*.2;
    from.set([cx + lx*Math.cos(rot), cy + ly + lx*Math.sin(tilt)*.3, cz + lx*Math.sin(rot)], q*3);
    // Target: a bar of the desk (day index), stacked up to the bar's height; extra points trace the buffer line.
    const k = q % (days*3), day = k % days;
    const h = D.bars[day], below = h < D.buffer;
    let tx, ty, tz;
    if (q % 7 === 0) { tx = (Math.random()-.5)*days*bw; ty = D.buffer*5; tz = (Math.random()-.5)*.25 + 1; }
    else { tx = (day - days/2)*bw; ty = Math.random()*h*5; tz = (Math.random()-.5)*.3; }
    to.set([tx, ty - 2.2, tz], q*3);
    const cc = (q % 7 === 0 || below) ? COPPER : TEAL, b = 1.1 + Math.random()*1.1;
    col.set([cc.r*b, cc.g*b, cc.b*b], q*3); sd[q] = Math.random();
  }
}
const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('color', new THREE.BufferAttribute(col, 3));
const pts = new THREE.Points(g, new THREE.PointsMaterial({size:.16, map:dotTexture(), vertexColors:true, transparent:true, depthWrite:false,
  blending:THREE.AdditiveBlending})); scene.add(pts);
// Faint tile frames that fade as the data leaves them.
const frames = [];
for (let t = 0; t < tiles; t++) {
  const q = t*per, q2 = t*per + per - 1;
  const a = new THREE.Vector3(...from.slice(q*3, q*3+3)), b = new THREE.Vector3(...from.slice(q2*3, q2*3+3));
  const box = new THREE.Box3().setFromPoints([a, b]); const s = new THREE.Vector3(); box.getSize(s); const c = new THREE.Vector3(); box.getCenter(c);
  const f = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(Math.max(.1,s.x)+.3, Math.max(.1,s.y)+.3, Math.max(.05,s.z)+.05)),
    new THREE.LineBasicMaterial({color:TEAL, transparent:true, opacity:.35})); f.position.copy(c); scene.add(f); frames.push(f);
}
const glow = new THREE.Mesh(new THREE.PlaneGeometry(days*bw + 2, .02), new THREE.MeshBasicMaterial({color:COPPER.clone().multiplyScalar(1.15)}));
glow.position.set(0, D.buffer*5 - 2.2, 1); scene.add(glow);
let scrollP = 0, mx = 0, my = 0;
addEventListener('pointermove', e => { mx = e.clientX/innerWidth - .5; my = e.clientY/innerHeight - .5; });
try { const host = window.frameElement, pw = window.parent;
  if (host) { const f = () => { const r = host.getBoundingClientRect(); const vh = pw.innerHeight || 900;
      scrollP = Math.max(0, Math.min(1, (vh*.55 - r.top) / (r.height + vh*.25))); };
    pw.addEventListener('scroll', f, {passive:true, capture:true}); setInterval(f, 250); f(); } } catch(e) {}
const ease = t => t<.5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2;
S.loop(t => {
  const auto = reduced ? 1 : Math.min(1, Math.max(0, (t - .8) / 3.2)) * D.autoMorph;
  const m = ease(Math.max(auto, scrollP));
  for (let q = 0; q < N; q++) {
    const s = sd[q], w = reduced ? 0 : Math.sin(t*1.3 + s*20)*.05*(1-m*.7);
    const mq = Math.min(1, Math.max(0, m*1.35 - s*.35));
    pos[q*3]   = from[q*3]  + (to[q*3]  - from[q*3])*mq + w;
    pos[q*3+1] = from[q*3+1]+ (to[q*3+1]- from[q*3+1])*mq + w;
    pos[q*3+2] = from[q*3+2]+ (to[q*3+2]- from[q*3+2])*mq;
  }
  g.attributes.position.needsUpdate = true;
  frames.forEach(f => f.material.opacity = .35*(1-m));
  glow.material.opacity = m*.55; glow.material.transparent = true; glow.scale.x = .05 + m*.95;
  const z = 15 - scrollP*6.5;  // scroll-to-zoom
  camera.position.x += ((mx*3) - camera.position.x)*.04; camera.position.y += ((1.2 - my*2 + scrollP*.8) - camera.position.y)*.04;
  camera.position.z += (z - camera.position.z)*.08; camera.lookAt(D.lookX, .4, 0);
  pts.rotation.y = reduced ? 0 : Math.sin(t*.15)*.12*(1-m*.6);
});
"""


def _html(body: str, data: dict, overlay: str = "") -> str:
    payload = json.dumps(data).replace("</", "<\\/")
    return HEAD + overlay + '<script type="module">' + KIT + body.replace("__DATA__", payload) + "</script></body></html>"


LEGEND = ('<div class="legend"><span><i style="background:#14B8A6;box-shadow:0 0 8px #14B8A6"></i>balance at or above buffer</span><br>'
          '<span><i style="background:#C87D4B;box-shadow:0 0 8px #C87D4B"></i>below your buffer</span><br>'
          '<span><i style="background:#5EEAD4"></i>money in &nbsp;<i style="background:#E3A47A"></i>money out</span>__EXTRA__</div>'
          '<div class="hint">Hover a column for the day and its source rows</div>')


def _days(fc) -> list[dict]:
    return [{"label": d.day.strftime("%a %d %b"), "short": d.day.strftime("%d %b"), "balance": float(d.balance),
             "ins": [float(e.amount) for e in d.events if e.amount > 0],
             "outs": [float(-e.amount) for e in d.events if e.amount < 0],
             "events": [f"{e.label} {'+' if e.amount > 0 else '−'}{abs(e.amount):,.0f} · row {e.row}" for e in d.events]}
            for d in fc.days]


def cash_sculpture(fc, compare=None, height: int = 520):
    data = {"days": _days(fc), "buffer": None if fc.buffer is None else float(fc.buffer), "currency": fc.currency,
            "compare": [{"balance": float(d.balance)} for d in compare.days] if compare is not None else None}
    extra = "<br><span><i style=\"background:none;border:1px solid #C87D4B\"></i>tested decision</span>" if compare is not None else ""
    components.html(_html(CASH, data, LEGEND.replace("__EXTRA__", extra)), height=height)


def margin_crown(rows: list[dict], floor: float, overall, height: int = 500):
    jobs = [{"ref": r.get("reference") or f"row {r['row']}", "category": r.get("category"), "margin": float(r["margin_pct"]),
             "typed": None if r.get("sheet_margin_pct") is None else float(r["sheet_margin_pct"]),
             "revenue": float(r["revenue"]), "cost": float(r["cost"]), "source": r["source"], "row": r["row"]} for r in rows]
    data = {"jobs": jobs, "floor": float(floor), "overall": None if overall is None else float(overall),
            "maxRevenue": max([j["revenue"] for j in jobs] or [1])}
    legend = ('<div class="legend"><span><i style="background:#14B8A6;box-shadow:0 0 8px #14B8A6"></i>job at or above floor</span><br>'
              '<span><i style="background:#C87D4B;box-shadow:0 0 8px #C87D4B"></i>below your margin floor</span><br>'
              '<span>height = computed margin · width = revenue</span></div>'
              '<div class="hint">Hover a shard for the job and its source row</div>')
    components.html(_html(CROWN, data, legend), height=height)


HERO_BARS = [15, 16, 14, 17.5, 16.5, 15, 18, 18, 9, 9, 9, 8.2, 7.2, 7.2, 11.8, 10, 4.8, 4.8, 4.8, 4, 10, 13, 13, 13, 13, 13,
             11, 11, 11, 11]


def hero(height: int = 420, copy: str = "", auto_morph: float = 1.0, look_x: float = 0.0):
    """Scattered spreadsheet tiles assemble into one 30-day desk. Scroll the page to zoom in."""
    data = {"bars": [b / 10 for b in HERO_BARS], "buffer": 1.0, "autoMorph": auto_morph, "lookX": look_x}
    components.html(_html(HERO, data, copy), height=height)
