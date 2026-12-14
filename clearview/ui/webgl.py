"""Advanced WebGL graphics (Three.js r170): bloom, physical materials, particle money-flows, labels.

Every scene shares one kit: obsidian #F6F7F9 stage, emerald-teal #047857 and burnished-copper #D97706,
ACES tone mapping, a soft studio environment for reflections, Unreal bloom, damped orbit controls,
click-to-activate scroll zoom (so the page still scrolls), pause when off-screen, reduced-motion support
and a plain-text fallback when WebGL or the CDN is unavailable. The numbers drawn are the same ones
shown in the cards and tables; nothing here calculates anything.
"""
from __future__ import annotations

import json

import streamlit.components.v1 as components

# Three.js r170 is vendored under static/three (MIT, see static/three/LICENSE): no network request leaves the app.
THREE_BASE = "./app/static/three/"

HEAD = """<!doctype html><html><head><meta charset="utf-8">
<script type="importmap">{"imports":{"three":"%sthree.module.min.js","three/addons/":"%saddons/"}}</script>
<style>
@font-face{font-family:Inter;src:url(app/static/fonts/inter.woff2) format('woff2');font-weight:100 900}
@font-face{font-family:Sora;src:url(app/static/fonts/sora.woff2) format('woff2');font-weight:100 800}
html,body{margin:0;height:100%%;background:#F6F7F9;overflow:hidden;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#0F172A;font-feature-settings:'tnum','cv11'}
.lbl.big,.lbl.teal,.legend b{font-family:Sora,Inter,sans-serif}
canvas{display:block}
#wrap{position:absolute;inset:0}
.tip{position:absolute;pointer-events:none;background:#FFFFFFF2;border:1px solid #E2E8F0;color:#0F172A;font-size:12px;
 padding:8px 10px;border-radius:10px;display:none;max-width:280px;line-height:1.5;box-shadow:0 12px 30px -10px #0F172A40;z-index:5}
.tip b{color:#047857}.tip .cu{color:#D97706}.tip .tl{color:#047857}.tip .mu{color:#64748B}
.lbl{color:#64748B;font-size:10.5px;letter-spacing:.04em;white-space:nowrap;text-shadow:0 1px 4px #fff}
.lbl.big{color:#B45309;font-size:12px;font-weight:700;background:#FFF7EDee;border:1px solid #F59E0B88;border-radius:8px;padding:3px 8px}
.lbl.teal{color:#047857;font-size:12px;font-weight:700;background:#ECFDF5ee;border:1px solid #04785788;border-radius:8px;padding:3px 8px}
.legend{position:absolute;right:14px;top:12px;font-size:11.5px;color:#64748B;text-align:right;line-height:1.8;z-index:4;pointer-events:none}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin:0 6px -1px 0;vertical-align:baseline}
.hint{position:absolute;left:14px;bottom:10px;font-size:11.5px;color:#94A3B8;z-index:4;pointer-events:none;transition:opacity .4s}
.gate{position:absolute;inset:0;display:flex;align-items:flex-end;justify-content:center;padding-bottom:40px;cursor:pointer;z-index:6;
 background:linear-gradient(transparent 62%%,#F6F7F9aa)}
.gate span{border:1px solid #047857;border-radius:999px;padding:7px 15px;background:#FFFFFFee;font-size:13px;color:#065F46;
 box-shadow:0 0 24px #04785733}
.slab{min-width:150px;font-family:Inter,sans-serif;pointer-events:none}
.slab.l .in{text-align:right;transform:translateX(-50%%)} .slab.r .in{transform:translateX(50%%)}
.slab small{display:block;color:#64748B;font-size:10.5px;letter-spacing:.12em;text-transform:uppercase}
.slab b{display:block;font-family:Sora,Inter,sans-serif;font-size:16px;font-weight:600;color:#047857;letter-spacing:-.02em;text-shadow:0 0 18px #04785733}
.slab b.alert{color:#B45309;text-shadow:0 0 18px #D9770633} .slab b.muted{color:#475569;text-shadow:none}
.slab em{display:block;color:#64748B;font-size:11px;font-style:normal;max-width:240px;white-space:normal}
.tip code{font-family:'JetBrains Mono',monospace;font-size:10.5px;color:#047857}
@font-face{font-family:'JetBrains Mono';src:url(app/static/fonts/jetbrains-mono.woff2) format('woff2');font-weight:100 800}
.hud{position:absolute;left:16px;top:14px;z-index:4;pointer-events:none;font-family:Inter,sans-serif;background:linear-gradient(160deg,#FFFFFFF0,#FFFFFFdd);border:1px solid #E2E8F0;border-radius:14px;padding:12px 14px;min-width:230px;box-shadow:0 18px 40px -20px #04785788;backdrop-filter:blur(6px)}
.hud .k{color:#047857;font-size:10.5px;letter-spacing:.16em;text-transform:uppercase;font-weight:700}
.hud .row{display:flex;justify-content:space-between;gap:16px;margin-top:6px;color:#64748B;font-size:12px}
.hud .row b{font-family:Sora,Inter,sans-serif;color:#0F172A;font-size:14px;font-weight:600;font-variant-numeric:tabular-nums}
.hud .row b.cu{color:#B45309} .hud .last{margin-top:8px;color:#94A3B8;font-size:11px}
.runtrack{position:absolute;left:16px;right:16px;bottom:12px;height:3px;background:#E2E8F0;border-radius:3px;z-index:4;pointer-events:none}
.runtrack i{display:block;height:100%%;width:0;background:linear-gradient(90deg,#047857,#047857);border-radius:3px;box-shadow:0 0 12px #047857}
@media (max-width:620px){.legend{display:none}.hud{min-width:0;left:10px;top:10px;padding:9px 11px}.hud .row{gap:10px;font-size:11px}.hud .row b{font-size:12.5px}.hint{display:none}}
.fallback{position:absolute;inset:0;display:none;align-items:center;justify-content:center;color:#64748B;font-size:13px;text-align:center;padding:20px}
</style></head><body><div id="wrap"></div><div class="tip" id="tip"></div>
<div class="fallback" id="fallback">3D view unavailable on this device. The chart and tables show the same numbers.</div>
<script>setTimeout(()=>{if(!window.__cv3d){document.getElementById('fallback').style.display='flex';
 const g=document.querySelector('.gate'); if(g) g.style.display='none';}},9000);</script>
""" % (THREE_BASE, THREE_BASE)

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

const TEAL = new THREE.Color('#047857'), COPPER = new THREE.Color('#D97706'), OBS = new THREE.Color('#F6F7F9');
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
  scene.add(new THREE.HemisphereLight(0x34D399, 0xFDE7C2, .35));
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(10, 18, 12); scene.add(key);
  const rim = new THREE.DirectionalLight(0xD97706, .9); rim.position.set(-14, 8, -10); scene.add(rim);
  const fill = new THREE.DirectionalLight(0x047857, .6); fill.position.set(14, 4, 8); scene.add(fill);
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloomPass = new UnrealBloomPass(new THREE.Vector2(256, 256), bloom * .18, .5, .82);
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
    new THREE.MeshStandardMaterial({color:0xF1F5F9, metalness:.35, roughness:.72}));
  disc.rotation.x = -Math.PI/2; scene.add(disc);
  const ringMat = new THREE.MeshBasicMaterial({color:TEAL, transparent:true, opacity:.10});
  for (let r = 3; r < radius; r += 3) {
    const ring = new THREE.Mesh(new THREE.RingGeometry(r-.012, r+.012, 128), ringMat);
    ring.rotation.x = -Math.PI/2; ring.position.y = .002; scene.add(ring);
  }
  return disc;
}


// Scroll progress of this iframe inside the page (0 = just entering at the bottom, 1 = passed the middle).
function hostProgress() {
  const st = {p: 0};
  try { const host = window.frameElement, pw = window.parent;
    const upd = () => { const r = host.getBoundingClientRect(), vh = pw.innerHeight;
      st.p = Math.max(0, Math.min(1, (vh - r.top) / (vh*.5 + r.height*.5))); };
    pw.document.addEventListener('scroll', upd, {capture:true, passive:true}); upd();
  } catch(e) { st.p = 1; }
  return st;
}

// Progress through a pinned (sticky) scroll stage: 0 when it pins, 1 when it releases. Unpinned → null.
function pinProgress() {
  const st = {p: null};
  try { const host = window.frameElement, box = host.parentElement, pw = window.parent;
    const upd = () => { const r = box.getBoundingClientRect(), room = r.height - host.offsetHeight;
      st.p = room > 80 ? Math.max(0, Math.min(1, (64 - r.top) / room)) : null; };
    pw.document.addEventListener('scroll', upd, {capture:true, passive:true}); pw.addEventListener('resize', upd); upd();
    st.update = upd;
  } catch(e) {}
  return st;
}
const ease3 = t => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);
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
  depthWrite:false, blending:THREE.NormalBlending, sizeAttenuation:true}));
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
  new THREE.MeshPhysicalMaterial({color:0xE2E8F0, metalness:0, roughness:.05, transmission:.9, thickness:.6, transparent:true, opacity:.35, side:THREE.DoubleSide}));
shell.position.y = H/2; scene.add(shell);
const overall = D.overall ?? 0, ok = overall >= D.floor;
const liquid = new THREE.Mesh(new THREE.CylinderGeometry(.9, .9, 1, 64), new THREE.MeshPhysicalMaterial({color:(ok?TEAL:COPPER).clone().multiplyScalar(.7),
  emissive: ok?TEAL:COPPER, emissiveIntensity:.35, roughness:.2, metalness:.1, clearcoat:1}));
scene.add(liquid);
label(D.overall === null ? 'No usable jobs' : `Overall ${overall}%`, ok ? 'teal' : 'big', new THREE.Vector3(0, Y(overall) + .6, 0));
S.picker(hits, u => `<b>${esc(u.j.ref)}</b> · ${esc(u.j.category || '')}<br>Margin <b>${u.j.margin}%</b> (computed)` +
  (u.j.typed !== null ? `<br>Typed in sheet: ${u.j.typed}%` : '') +
  `<br>Revenue ${fmt(u.j.revenue)} · Cost ${fmt(u.j.cost)}` + (u.below ? `<br><span class="cu">Below your ${D.floor}% floor</span>` : '') +
  `<br><span style="color:#64748B">${esc(u.j.source)} · row ${u.j.row}</span>`);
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
  blending:THREE.NormalBlending})); scene.add(pts);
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


LATTICE = r"""
const D = __DATA__;
const S = stage({fov:38, bloom:.75, fog:[26,70]});
const {scene, camera, label} = S;
const G = D.groups, cube = .44, pitch = .54, wide = 3, deep = 2;
const span = 4.6, x0 = -(G.length-1)*span/2;
floorDisc(scene, 22);
const geo = new RoundedBoxGeometry(cube, cube, cube, 2, .05);
const okMat = new THREE.MeshPhysicalMaterial({color:TEAL.clone().multiplyScalar(.55), emissive:TEAL, emissiveIntensity:.16,
  metalness:.4, roughness:.15, clearcoat:1, clearcoatRoughness:.1});
const badMat = new THREE.MeshPhysicalMaterial({color:COPPER.clone().multiplyScalar(.7), emissive:COPPER, emissiveIntensity:.55,
  metalness:.4, roughness:.2, clearcoat:1});
const ruleMat = new THREE.MeshPhysicalMaterial({color:0xCBD5E1, emissive:0x64748B, emissiveIntensity:.08, metalness:.3, roughness:.4,
  transparent:true, opacity:.55});
const slotMat = new THREE.LineBasicMaterial({color:COPPER, transparent:true, opacity:.55});
const boxes = [], hits = [];
let maxH = 1;
G.forEach((g, gi) => {
  const cx = x0 + gi*span;
  let k = 0;
  g.rows.forEach(r => {
    const layer = Math.floor(k / (wide*deep)), q = k % (wide*deep);
    const home = new THREE.Vector3(cx + (q % wide - (wide-1)/2)*pitch, .2 + layer*pitch, (Math.floor(q / wide) - (deep-1)/2)*pitch);
    k++;
    maxH = Math.max(maxH, home.y);
    let target = home.clone(), mat = okMat;
    if (!r.ok) {
      mat = r.kind === 'problem' ? badMat : ruleMat;
      // Excluded rows hover outside the tower, tethered to the slot they would have filled.
      const a = (boxes.length * 2.399) % (Math.PI*2);
      target = new THREE.Vector3(cx + 1.5 + Math.cos(a)*.45, home.y + .6 + Math.sin(a)*.45, 1.1 + Math.sin(a*1.7)*.45);
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([home, target]), r.kind === 'problem' ? slotMat : new THREE.LineBasicMaterial({color:0x94A3B8, transparent:true, opacity:.35}));
      scene.add(line);
      const ghost = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(cube, cube, cube)), line.material);
      ghost.position.copy(home); scene.add(ghost);
    }
    const m = new THREE.Mesh(geo, mat);
    const from = new THREE.Vector3((Math.random()-.5)*26, 6 + Math.random()*10, (Math.random()-.5)*16);
    m.position.copy(from);
    m.userData = {tip:true, r, g, from, target, seed:Math.random()};
    scene.add(m); boxes.push(m); hits.push(m);
  });
  label(g.name, 'teal', new THREE.Vector3(cx, -.2, 1.9));
  label(`${g.ok} usable · ${g.problems} unreadable · ${g.rules} by rule${g.more ? ` · +${g.more} not drawn` : ''}`, '', new THREE.Vector3(cx, -.75, 1.9));
});
if (!G.length) label('No verified data yet. Upload a sheet below.', 'big', new THREE.Vector3(0, 1.5, 0));
const R = Math.max(9, G.length*span*.84);
camera.position.set(R*.15, maxH + 3.2, R*.85); S.orbit.target.set(0, maxH*.38, 0);
S.picker(hits, u => `<b>${esc(u.g.name)}</b> · sheet row ${u.r.row}<br>` +
  (u.r.ok ? `<span class="tl">Used on the desk</span>${u.r.label ? '<br>' + esc(u.r.label) : ''}`
          : `<span class="cu">${u.r.kind === 'problem' ? 'Left out: unknown, not zero' : 'Left out by rule'}</span><br>${esc(u.r.reason)}`) +
  `<br><span class="mu">${esc(u.g.source)}</span>`);
const prog = hostProgress();
S.loop(t => {
  const f = reduced ? 1 : ease3(Math.max(Math.min(1, t/2.2), prog.p*1.15));
  boxes.forEach(b => {
    const u = b.userData, local = ease3(f*1.25 - u.seed*.25);
    b.position.lerpVectors(u.from, u.target, local);
    if (!u.r.ok && !reduced) b.position.y += Math.sin(t*1.4 + u.seed*9)*.06*local;
    b.rotation.y = (1-local)*u.seed*6;
  });
  badMat.emissiveIntensity = .45 + Math.sin(t*2.4)*.15;
});
"""

REPORT = r"""
const D = __DATA__;
const S = stage({fov:34, bloom:.65, fog:[24,60]});
const {scene, camera, label} = S;
floorDisc(scene, 16);
const slabs = [], hits = [];
const w = 7.2, d = 4.6, n = D.slabs.length;
D.slabs.forEach((sl, i) => {
  const c = sl.tone === 'alert' ? COPPER : (sl.tone === 'muted' ? new THREE.Color('#64748B') : TEAL);
  const g = new THREE.Group();
  const glass = new THREE.Mesh(new RoundedBoxGeometry(w, .12, d, 3, .05), new THREE.MeshPhysicalMaterial({
    color:0xE2E8F0, metalness:.2, roughness:.08, transmission:.55, thickness:.4, clearcoat:1, clearcoatRoughness:.06,
    transparent:true, opacity:.82, emissive:c, emissiveIntensity:.05}));
  glass.userData = {tip:true, sl, i};
  g.add(glass); hits.push(glass);
  const edge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(w, .12, d)),
    new THREE.LineBasicMaterial({color:c.clone().multiplyScalar(1.4), transparent:true, opacity:.75}));
  g.add(edge);
  const bar = new THREE.Mesh(new THREE.BoxGeometry(w*.92*Math.max(.06, Math.min(1, sl.fill ?? .5)), .03, .08),
    new THREE.MeshBasicMaterial({color:c.clone().multiplyScalar(2)}));
  bar.position.set(-w*.46 + w*.46*Math.max(.06, Math.min(1, sl.fill ?? .5)), .08, d/2 - .25); g.add(bar);
  const el = document.createElement('div'); el.className = 'slab';
  const left = i % 2 === 1;
  el.classList.add(left ? 'l' : 'r');
  el.innerHTML = `<div class="in"><small>${esc(sl.title)}</small><b class="${sl.tone}">${esc(sl.value)}</b></div>`;
  const o = new CSS2DObject(el); o.position.set(left ? -w/2 - .35 : w/2 + .35, .06, 0); g.add(o);
  g.userData = {base:i, lift:0};
  scene.add(g); slabs.push(g);
});
label(D.title, 'teal', new THREE.Vector3(0, -.6, d/2 + .8));
const H = .25 + (n-1)*.74;
camera.position.set(0, H*.62 + 4.2, H*.6 + 13.5); S.orbit.target.set(0, H*.46, 0); S.orbit.autoRotate = false;
S.orbit.minAzimuthAngle = -.7; S.orbit.maxAzimuthAngle = .7;
let hover = -1;
S.renderer.domElement.addEventListener('pointermove', () => hover = -1);
S.renderer.domElement.addEventListener('pointerleave', () => hover = -1);
S.picker(hits, u => { hover = u.i; return `<b>${esc(u.sl.title)}</b><br>${esc(u.sl.value)}` + (u.sl.note ? `<br>${esc(u.sl.note)}` : '') + `<br><span class="mu">${esc(u.sl.source || '')}</span>`; });
const prog = hostProgress();
S.loop(t => {
  const open = reduced ? 1 : ease3(Math.max(Math.min(1, t/2.4)*.55, prog.p));
  slabs.forEach((g, i) => {
    const want = i === hover ? .55 : 0;
    g.userData.lift += (want - g.userData.lift) * .12;
    g.position.y = .25 + i*(.16 + open*.58) + g.userData.lift;
    g.position.z = -i*.05*open;
    g.rotation.y = reduced ? 0 : Math.sin(t*.4 + i*.6)*.025*open;
  });
});
"""

CHAIN = r"""
const D = __DATA__;
const S = stage({fov:36, bloom:.8, fog:[24,62]});
const {scene, camera, label} = S;
floorDisc(scene, 18);
const E = D.entries, n = E.length, rad = 4.6, step = .52, rise = .3;
const pts = [], hits = [];
const geo = new RoundedBoxGeometry(.78, .34, .46, 2, .06);
const mats = {
  data: new THREE.MeshPhysicalMaterial({color:TEAL.clone().multiplyScalar(.5), emissive:TEAL, emissiveIntensity:.2, metalness:.5, roughness:.15, clearcoat:1}),
  control: new THREE.MeshPhysicalMaterial({color:COPPER.clone().multiplyScalar(.6), emissive:COPPER, emissiveIntensity:.3, metalness:.5, roughness:.18, clearcoat:1}),
  other: new THREE.MeshPhysicalMaterial({color:0xCBD5E1, emissive:0x10B981, emissiveIntensity:.06, metalness:.6, roughness:.25, clearcoat:1}),
  broken: new THREE.MeshPhysicalMaterial({color:0x5a1d10, emissive:0xff5a36, emissiveIntensity:.8, metalness:.3, roughness:.3})};
E.forEach((e, i) => {
  const a = i*step, p = new THREE.Vector3(Math.cos(a)*rad, .5 + i*rise, Math.sin(a)*rad);
  pts.push(p);
  const m = new THREE.Mesh(geo, i >= D.breakAt && D.breakAt >= 0 ? mats.broken : mats[e.kind]);
  m.position.copy(p); m.lookAt(0, p.y, 0);
  m.userData = {tip:true, e, i, y:p.y};
  scene.add(m); hits.push(m);
});
if (n > 1) {
  const curve = new THREE.CatmullRomCurve3(pts);
  const okLen = D.breakAt < 0 ? 1 : Math.max(0, (D.breakAt - .5) / (n - 1));
  const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, n*12, .035, 8, false),
    new THREE.MeshBasicMaterial({color: D.breakAt < 0 ? TEAL.clone().multiplyScalar(1.5) : COPPER.clone().multiplyScalar(1.5), transparent:true, opacity:.8}));
  scene.add(tube);
  // A verification pulse runs up the chain, re-checking each link.
  const pulse = new THREE.Sprite(new THREE.SpriteMaterial({map:dotTexture(), color:0x10B981, blending:THREE.NormalBlending, depthWrite:false}));
  pulse.scale.setScalar(.42); scene.add(pulse); S.pulse = {pulse, curve, okLen};
}
const core = new THREE.Mesh(new THREE.CylinderGeometry(.5, .5, n*rise + 1.4, 48, 1, true),
  new THREE.MeshPhysicalMaterial({color:0xE2E8F0, transmission:.7, roughness:.05, thickness:.6, transparent:true, opacity:.4, side:THREE.DoubleSide}));
core.position.y = (n*rise + 1.4)/2; scene.add(core);
label(D.verdict, D.breakAt < 0 ? 'teal' : 'big', new THREE.Vector3(0, n*rise + 1.6, 0));
const top = n*rise + 1;
camera.position.set(12, top*.7 + 4, 13); S.orbit.target.set(0, top*.45, 0); S.orbit.autoRotateSpeed = .55;
S.picker(hits, u => `<b>#${u.i + 1} · ${esc(u.e.action)}</b><br>${esc(u.e.actor)} · ${esc(u.e.at)} UTC<br>` +
  `<span class="mu">hash</span> <code>${esc(u.e.hash)}</code>` + (u.i >= D.breakAt && D.breakAt >= 0 ? '<br><span class="cu">Not verified</span>' : ''));
const prog = hostProgress();
S.loop(t => {
  const f = reduced ? 1 : ease3(Math.max(Math.min(1, t/2.5), prog.p*1.1));
  hits.forEach((m, i) => { const k = ease3(f*1.4 - i/n*.4); m.position.y = m.userData.y * k; m.scale.setScalar(.2 + .8*k); });
  if (S.pulse) { const {pulse, curve, okLen} = S.pulse; const u = ((t*.12) % 1) * (okLen || 1);
    pulse.position.copy(curve.getPointAt(Math.min(.999, u))); pulse.position.y *= ease3(f*1.4 - u*.4); }
});
"""





def _html(body: str, data: dict, overlay: str = "") -> str:
    payload = json.dumps(data).replace("</", "<\\/")
    return HEAD + overlay + '<script type="module">' + KIT + body.replace("__DATA__", payload) + "</script></body></html>"


LEGEND = ('<div class="legend"><span><i style="background:#047857;box-shadow:0 0 8px #047857"></i>balance at or above buffer</span><br>'
          '<span><i style="background:#D97706;box-shadow:0 0 8px #D97706"></i>below your buffer</span><br>'
          '<span><i style="background:#047857"></i>money in &nbsp;<i style="background:#D97706"></i>money out</span>__EXTRA__</div>'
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
    extra = "<br><span><i style=\"background:none;border:1px solid #D97706\"></i>tested decision</span>" if compare is not None else ""
    components.html(_html(CASH, data, LEGEND.replace("__EXTRA__", extra)), height=height)


def margin_crown(rows: list[dict], floor: float, overall, height: int = 500):
    jobs = [{"ref": r.get("reference") or f"row {r['row']}", "category": r.get("category"), "margin": float(r["margin_pct"]),
             "typed": None if r.get("sheet_margin_pct") is None else float(r["sheet_margin_pct"]),
             "revenue": float(r["revenue"]), "cost": float(r["cost"]), "source": r["source"], "row": r["row"]} for r in rows]
    data = {"jobs": jobs, "floor": float(floor), "overall": None if overall is None else float(overall),
            "maxRevenue": max([j["revenue"] for j in jobs] or [1])}
    legend = ('<div class="legend"><span><i style="background:#047857;box-shadow:0 0 8px #047857"></i>job at or above floor</span><br>'
              '<span><i style="background:#D97706;box-shadow:0 0 8px #D97706"></i>below your margin floor</span><br>'
              '<span>height = computed margin · width = revenue</span></div>'
              '<div class="hint">Hover a shard for the job and its source row</div>')
    components.html(_html(CROWN, data, legend), height=height)


HERO_BARS = [15, 16, 14, 17.5, 16.5, 15, 18, 18, 9, 9, 9, 8.2, 7.2, 7.2, 11.8, 10, 4.8, 4.8, 4.8, 4, 10, 13, 13, 13, 13, 13,
             11, 11, 11, 11]


def hero(height: int = 420, copy: str = "", auto_morph: float = 1.0, look_x: float = 0.0):
    """Scattered spreadsheet tiles assemble into one 30-day desk. Scroll the page to zoom in."""
    data = {"bars": [b / 10 for b in HERO_BARS], "buffer": 1.0, "autoMorph": auto_morph, "lookX": look_x}
    components.html(_html(HERO, data, copy), height=height)


def data_lattice(groups: list[dict], height: int = 460):
    """groups: [{name, source, rows: [{row, ok, kind, reason, label}]}]. Usable rows build each tower; excluded rows
    float beside it, tethered to the slot they would have filled."""
    out = []
    for g in groups:
        rows = g["rows"]
        shown = rows[:240]
        out.append({"name": g["name"], "source": g["source"], "rows": shown, "more": len(rows) - len(shown),
                    "ok": sum(1 for r in rows if r["ok"]), "problems": sum(1 for r in rows if r.get("kind") == "problem"),
                    "rules": sum(1 for r in rows if not r["ok"] and r.get("kind") != "problem")})
    legend = ('<div class="legend"><span><i style="background:#047857;box-shadow:0 0 8px #047857"></i>row used on the desk</span><br>'
              '<span><i style="background:#D97706;box-shadow:0 0 8px #D97706"></i>left out: unreadable (unknown, not zero)</span><br>'
              '<span><i style="background:#94A3B8"></i>left out by rule (closed, cancelled, nothing due)</span></div>'
              '<div class="hint">Hover a cube for its sheet row and why</div>')
    components.html(_html(LATTICE, {"groups": out}, legend), height=height)


def report_stack(title: str, slabs: list[dict], height: int = 480):
    """Exploded view of the management pack: one glass slab per section, each carrying its real figure."""
    legend = ('<div class="legend"><span><i style="background:#047857;box-shadow:0 0 8px #047857"></i>on track</span><br>'
              '<span><i style="background:#D97706;box-shadow:0 0 8px #D97706"></i>needs attention</span></div>'
              '<div class="hint">Scroll to open the pack · hover a layer to lift it</div>')
    components.html(_html(REPORT, {"title": title, "slabs": slabs}, legend), height=height)


CONTROL_ACTIONS = ("revert", "freeze", "unfreeze", "sign", "settings", "member")
DATA_ACTIONS = ("upload", "verify", "reject", "sandbox", "scenario")


def audit_helix(log: list[dict], ok: bool, verdict: str, break_id: int | None = None, height: int = 520):
    """The hash-chained audit log as a rising helix of blocks; a pulse re-walks the verified links."""
    entries = []
    for r in sorted(log, key=lambda r: r["id"])[-60:]:
        a = str(r["action"]).lower()
        kind = "control" if any(k in a for k in CONTROL_ACTIONS) else "data" if any(k in a for k in DATA_ACTIONS) else "other"
        entries.append({"id": r["id"], "at": str(r["at"])[:16], "actor": r["actor"], "action": r["action"], "hash": r["hash"][:20] + "…",
                        "kind": kind})
    brk = -1
    if not ok and break_id is not None:
        brk = next((i for i, e in enumerate(entries) if e["id"] >= break_id), -1)
    legend = ('<div class="legend"><span><i style="background:#047857;box-shadow:0 0 8px #047857"></i>data: upload, verify, test</span><br>'
              '<span><i style="background:#D97706;box-shadow:0 0 8px #D97706"></i>control: revert, freeze, sign-off, settings</span><br>'
              '<span>each block hashes the one before it</span></div>'
              '<div class="hint">Hover a block for who did what, when</div>')
    components.html(_html(CHAIN, {"entries": entries, "verdict": verdict, "breakAt": brk}, legend), height=height)

