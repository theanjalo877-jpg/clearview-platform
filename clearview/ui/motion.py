"""Zoom-to-parallax for every page: each section rises and zooms into place as it scrolls into view, over a
layered depth backdrop that drifts at different speeds. Runs once in the page itself (not in an iframe) so it
survives reruns; honours prefers-reduced-motion and settles every section to `transform: none` when idle, so
fullscreen tables, dropdowns and tooltips behave exactly as without it."""
from __future__ import annotations

import streamlit.components.v1 as components

ENGINE = r"""
(function () {
  const W = window, D = document;
  if (W.__cvMotion) { W.__cvMotion.rescan(); return; }
  const reduce = W.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const css = D.createElement('style');
  css.id = 'cv-motion-css';
  css.textContent = `
  body{background:#07080A}
  .stApp{background:transparent!important}
  #cv-depth{position:fixed;inset:0;z-index:-1;pointer-events:none;overflow:hidden;background:#07080A}
  #cv-depth i{position:absolute;display:block;will-change:transform}
  #cv-depth .glow{inset:-20%;background:
     radial-gradient(900px 520px at 82% 8%,rgba(20,184,166,.16),transparent 60%),
     radial-gradient(700px 480px at 8% 92%,rgba(200,125,75,.10),transparent 62%),
     radial-gradient(600px 400px at 50% 55%,rgba(20,184,166,.05),transparent 70%)}
  #cv-depth .grid{left:-50%;right:-50%;bottom:-38%;height:90%;transform-origin:50% 100%;
     background-image:linear-gradient(rgba(20,184,166,.13) 1px,transparent 1px),linear-gradient(90deg,rgba(20,184,166,.10) 1px,transparent 1px);
     background-size:64px 64px;-webkit-mask-image:radial-gradient(ellipse 60% 70% at 50% 100%,#000 10%,transparent 72%);
     mask-image:radial-gradient(ellipse 60% 70% at 50% 100%,#000 10%,transparent 72%);opacity:.55}
  #cv-depth .dust{inset:-30% 0;opacity:.55;background-image:
     radial-gradient(1.2px 1.2px at 12% 18%,#5EEAD4 50%,transparent 51%),radial-gradient(1px 1px at 68% 34%,#E3A47A 50%,transparent 51%),
     radial-gradient(1.4px 1.4px at 38% 72%,#99F6E4 50%,transparent 51%),radial-gradient(1px 1px at 86% 82%,#5EEAD4 50%,transparent 51%),
     radial-gradient(1px 1px at 24% 52%,#C87D4B 50%,transparent 51%),radial-gradient(1.2px 1.2px at 56% 8%,#CCFBF1 50%,transparent 51%);
     background-size:420px 420px}
  #cv-depth .dust.far{opacity:.3;background-size:260px 260px;filter:blur(.4px)}
  .cv-m{transform-origin:50% 0%;backface-visibility:hidden}
  .cv-m.cv-stage{border-radius:18px;overflow:hidden;transform-origin:50% 50%}
  .stElementContainer:has(> iframe[height="0"]){display:none!important}
  .stMainBlockContainer{padding-bottom:84px!important}
  #cv-road{position:fixed;left:0;right:0;bottom:0;height:40px;z-index:60;pointer-events:none;
     background:linear-gradient(180deg,transparent,rgba(7,8,10,.82) 45%);opacity:0;transition:opacity .4s}
  #cv-road.on{opacity:1}
  #cv-road .lane{position:absolute;left:0;right:0;bottom:7px;height:2px;
     background:repeating-linear-gradient(90deg,rgba(147,161,168,.35) 0 18px,transparent 18px 34px)}
  #cv-road .trail{position:absolute;left:0;bottom:7px;height:2px;width:0;background:linear-gradient(90deg,transparent,#14B8A6);
     box-shadow:0 0 10px #14B8A6}
  #cv-road .marks i{position:absolute;bottom:3px;width:8px;height:8px;margin-left:-4px;border-radius:2px;background:#bb8251;
     box-shadow:0 0 0 1px #e5bf86 inset;transition:transform .3s,background .3s,box-shadow .3s}
  #cv-road .marks i.done{background:#14B8A6;box-shadow:0 0 10px #14B8A6;transform:translateY(-3px) scale(1.15)}
  #cv-road .truck{position:absolute;bottom:4px;left:0;filter:drop-shadow(0 4px 8px rgba(0,0,0,.6)) drop-shadow(0 0 10px rgba(20,184,166,.25))}
  @media (max-width:760px){#cv-road .truck{width:58px;height:26px}}
  @media (prefers-reduced-motion: reduce){#cv-depth i{transform:none!important}}`;
  D.head.appendChild(css);

  const depth = D.createElement('div');
  depth.id = 'cv-depth';
  depth.innerHTML = '<i class="glow"></i><i class="grid"></i><i class="dust far"></i><i class="dust"></i>';
  D.body.prepend(depth);
  const [glow, grid, far, dust] = depth.children;

  // The delivery truck rides along the bottom of the screen with your scroll position.
  const road = D.createElement('div');
  road.id = 'cv-road';
  road.innerHTML = `<div class="lane"></div><div class="marks"></div><div class="trail"></div>
    <svg class="truck" viewBox="0 0 76 34" width="76" height="34" aria-hidden="true">
      <rect x="3" y="22" width="66" height="5" rx="1.5" fill="#24344a"/>
      <rect x="4" y="4" width="40" height="18" rx="2" fill="#e1e8e8"/>
      <rect x="8" y="9" width="14" height="2" rx="1" fill="#36ad93" opacity=".9"/><rect x="8" y="13" width="22" height="1.6" rx=".8" fill="#9aa7ad"/>
      <path d="M46 9h12l9 8v6H46z" fill="#36ad93"/><path d="M50 11h7l5.5 5H50z" fill="#24344a"/>
      <rect x="68" y="18" width="3" height="3" rx="1" fill="#fff2c4"/><rect x="2" y="19" width="2.5" height="3" rx="1" fill="#ff5a36"/>
      <g class="w" style="transform-origin:16px 27px"><circle cx="16" cy="27" r="5.5" fill="#202331"/><circle cx="16" cy="27" r="2.2" fill="#b1c2cc"/><path d="M16 22.5v9M11.5 27h9" stroke="#59646e" stroke-width="1"/></g>
      <g class="w" style="transform-origin:57px 27px"><circle cx="57" cy="27" r="5.5" fill="#202331"/><circle cx="57" cy="27" r="2.2" fill="#b1c2cc"/><path d="M57 22.5v9M52.5 27h9" stroke="#59646e" stroke-width="1"/></g>
    </svg>`;
  D.body.appendChild(road);
  const truckEl = road.querySelector('.truck'), trail = road.querySelector('.trail'), marks = road.querySelector('.marks');
  const wheelsEl = road.querySelectorAll('.w');

  const PIN_MARK = 'id="cv-' + 'scrolly"';
  const mobile = () => W.innerWidth < 760;
  let items = [], scroller = null, ticking = false, mx = 0, my = 0;

  function kids(el) { return el ? Array.from(el.children) : []; }
  function add(el, order, kind) {
    if (!el || el.offsetHeight < 4) return;
    items.push({ el, order, kind });
  }
  function collect(block, vh) {
    kids(block).forEach(c => {
      const id = c.dataset.testid || '';
      if (id === 'stTabs') {
        c.querySelectorAll(':scope [data-testid="stTabPanel"] > [data-testid="stVerticalBlock"]').forEach(vb => collect(vb, vh));
        return;
      }
      const row = c.querySelector(':scope > [data-testid="stHorizontalBlock"]');
      if (row) {
        kids(row).forEach((col, i) => {
          if (col.offsetHeight > vh * 1.1) collect(col.querySelector(':scope > [data-testid="stVerticalBlock"]'), vh);
          else add(col, i, 'card');
        });
        return;
      }
      const inner = c.querySelector(':scope > [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlock"], :scope > [data-testid="stVerticalBlock"]');
      if (inner && c.offsetHeight > vh * 1.1) { collect(inner, vh); return; }
      const frame = c.querySelector(':scope > iframe');
      if (frame && (frame.srcdoc || '').includes(PIN_MARK)) { pin(c, frame, vh); return; }
      if (frame && frame.offsetHeight > 120) { add(c, 0, 'stage'); return; }
      add(c, 0, 'block');
    });
  }
  // Scrollytelling stage: the element gets extra scroll room and its iframe sticks while you scroll through it.
  function pin(box, frame, vh) {
    const h = parseInt(frame.getAttribute('height'), 10) || 560, room = Math.round(h + vh * 1.9);
    if (box.style.height !== room + 'px') { box.style.height = room + 'px'; box.style.setProperty('flex', `0 0 ${room}px`, 'important'); }
    Object.assign(frame.style, {position:'sticky', top:'64px', borderRadius:'18px', height: h + 'px', maxHeight: h + 'px'});
    box.dataset.cvPin = '1';
  }
  function rescan() {
    const root = D.querySelector('[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"]');
    scroller = D.querySelector('[data-testid="stMain"]') || D.scrollingElement;
    const before = new Set(items.map(i => i.el));
    const prev = new Map(items.map(i => [i.el, i]));
    items = [];
    if (root) collect(root, W.innerHeight);
    if (scroller && root) {  // one parcel on the road per section heading
      const total = Math.max(1, scroller.scrollHeight - scroller.clientHeight), base = scroller.getBoundingClientRect().top - scroller.scrollTop;
      const hs = Array.from(root.querySelectorAll('h3, h4')).map(h => Math.min(1, Math.max(0, (h.getBoundingClientRect().top - base - W.innerHeight * .5) / total)));
      marks.innerHTML = hs.map(f => `<i data-f="${f.toFixed(4)}" style="left:${(2 + f * 94).toFixed(2)}%"></i>`).join('');
    }
    items.forEach(i => {
      const old = prev.get(i.el); if (old) { i.ty = old.ty; i.s = old.s; }
      i.el.classList.add('cv-m');
      if (i.kind === 'stage') i.el.classList.add('cv-stage');
      i.fresh = !before.has(i.el);
    });
    Array.from(before).forEach(el => { if (!items.some(i => i.el === el)) { el.classList.remove('cv-m', 'cv-stage'); el.style.transform = ''; el.style.opacity = ''; el.style.willChange = ''; el.style.filter = ''; } });
    schedule();
  }
  const ease = t => 1 - Math.pow(1 - t, 3);
  function frame() {
    ticking = false;
    const vh = W.innerHeight, amp = mobile() ? .6 : 1;
    const st = scroller ? scroller.scrollTop : 0;
    const total = scroller ? Math.max(1, scroller.scrollHeight - scroller.clientHeight) : 1;
    const p = Math.min(1, st / total);
    road.classList.toggle('on', total > 200);
    const tw = truckEl.getBoundingClientRect().width || 76, x = (W.innerWidth * .02) + p * (W.innerWidth * .94 - tw);
    truckEl.style.transform = `translate3d(${x.toFixed(1)}px, ${reduce ? 0 : (Math.sin(st * .05) * .6).toFixed(2)}px, 0)`;
    trail.style.width = (x + tw * .1).toFixed(1) + 'px';
    wheelsEl.forEach(w => w.style.transform = `rotate(${(st * 1.6) % 360}deg)`);
    marks.querySelectorAll('i').forEach(m => m.classList.toggle('done', +m.dataset.f <= p + .005));
    if (!reduce) {
      glow.style.transform = `translate3d(${mx * -14}px, ${-st * .04 + my * -10}px, 0) scale(${1 + p * .14})`;
      grid.style.transform = `perspective(700px) rotateX(64deg) translate3d(${mx * -22}px, 0, 0) scale(${1 + p * .25})`;
      grid.style.backgroundPosition = `0 ${st * .45}px`;
      far.style.transform = `translate3d(${mx * -6}px, ${-st * .08}px, 0)`;
      dust.style.transform = `translate3d(${mx * -12}px, ${-st * .2}px, 0) scale(${1 + p * .1})`;
    }
    const rects = items.map(i => {  // untransformed position: remove what we applied last frame
      const b = i.el.getBoundingClientRect(), h = i.el.offsetHeight;
      const top = b.top - (i.ty || 0) - (i.kind === 'stage' ? (1 - (i.s || 1)) * h / 2 : 0);
      return { top, bottom: top + h, height: h };
    });
    items.forEach((it, n) => {
      const r = rects[n], el = it.el;
      if (reduce) { el.style.transform = ''; el.style.opacity = ''; return; }
      if (r.bottom < -vh * .6 || r.top > vh * 1.6) return;
      const delay = it.order * 46;
      const enter = Math.min(1, Math.max(0, (vh - r.top - delay) / (vh * .42)));
      const exit = Math.min(1, Math.max(0, (r.bottom + 40) / (vh * .38)));
      const k = ease(Math.min(enter, exit));
      const stage = it.kind === 'stage';
      const s = (stage ? .84 : .93) + (stage ? .16 : .07) * k;
      const drift = stage ? Math.max(-22, Math.min(22, (r.top + r.height / 2 - vh / 2) * -.05)) * k : 0;
      const ty = (1 - k) * (stage ? 70 : 46) * amp + drift * amp;
      const o = .12 + .88 * k;
      if (k > .995 && Math.abs(drift) < .5) {
        if (el.style.transform) { el.style.transform = ''; el.style.opacity = ''; el.style.willChange = ''; el.style.filter = ''; }
        it.ty = 0; it.s = 1;
      } else {
        it.ty = ty; it.s = s;
        el.style.willChange = 'transform,opacity';
        el.style.transform = `translate3d(0, ${ty.toFixed(1)}px, 0) scale(${s.toFixed(4)})`;
        el.style.opacity = o.toFixed(3);
        if (stage) el.style.filter = k < .98 ? `saturate(${.6 + .4 * k}) brightness(${.7 + .3 * k})` : '';
      }
    });
  }
  function schedule() { if (!ticking) { ticking = true; W.requestAnimationFrame(frame); } }

  D.addEventListener('scroll', schedule, { capture: true, passive: true });
  W.addEventListener('resize', () => { rescan(); }, { passive: true });
  W.addEventListener('pointermove', e => { mx = e.clientX / W.innerWidth - .5; my = e.clientY / W.innerHeight - .5; schedule(); }, { passive: true });
  let pending = 0;
  const quiet = '.js-plotly-plot,[data-testid="stDataFrame"],[data-testid="stDataFrameResizable"],#cv-depth,[data-baseweb]';
  new MutationObserver(muts => {
    if (!muts.some(m => m.target.nodeType === 1 && !m.target.closest(quiet))) return;
    clearTimeout(pending); pending = setTimeout(rescan, 140);
  }).observe(D.body, { childList: true, subtree: true });
  W.__cvMotion = { rescan };
  rescan();
})();
"""

LOADER = """<!doctype html><html><body><script>
(function(){
  try {
    const P = window.parent, D = P.document;
    if (P.__cvMotion) { P.__cvMotion.rescan(); return; }
    const s = D.createElement('script');
    s.id = 'cv-motion';
    s.textContent = %s;
    D.head.appendChild(s);
  } catch (e) { /* parent not reachable: the app simply renders without motion */ }
})();
</script></body></html>"""


def install():
    """Call once per run, at the top of the page."""
    import json
    components.html(LOADER % json.dumps(ENGINE), height=0)
