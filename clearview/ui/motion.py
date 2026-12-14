"""Zoom-to-parallax for every page: each section rises and zooms into place as it scrolls into view, over a
layered depth backdrop that drifts at different speeds. Runs once in the page itself (not in an iframe) so it
survives reruns; honours prefers-reduced-motion and settles every section to `transform: none` when idle, so
fullscreen tables, dropdowns and tooltips behave exactly as without it."""
from __future__ import annotations

import colorsys
import hashlib
import json
import os

import streamlit.components.v1 as components

ENGINE = r"""
(function () {
  const W = window, D = document;
  if (W.__cvMotion) { W.__cvMotion.rescan(); return; }
  const reduce = W.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const css = D.createElement('style');
  css.id = 'cv-motion-css';
  css.textContent = `
  body{background:#F6F7F9}
  .stApp{background:transparent!important}
  #cv-depth{position:fixed;inset:0;z-index:-1;pointer-events:none;overflow:hidden;background:#F6F7F9}
  #cv-depth i{position:absolute;display:block;will-change:transform}
  #cv-depth .glow{inset:-20%;background:
     radial-gradient(900px 520px at 82% 8%,rgba(var(--cv-tint),.10),transparent 60%),
     radial-gradient(700px 480px at 8% 92%,rgba(5,150,105,.08),transparent 62%),
     radial-gradient(600px 400px at 50% 55%,rgba(15,23,42,.02),transparent 70%)}
  #cv-depth .dust{inset:-30% 0;opacity:.55;background-image:
     radial-gradient(1.2px 1.2px at 12% 18%,#93C5FD 50%,transparent 51%),radial-gradient(1px 1px at 68% 34%,#FCD34D 50%,transparent 51%),
     radial-gradient(1.4px 1.4px at 38% 72%,#6EE7B7 50%,transparent 51%),radial-gradient(1px 1px at 86% 82%,#93C5FD 50%,transparent 51%),
     radial-gradient(1px 1px at 24% 52%,#F59E0B 50%,transparent 51%),radial-gradient(1.2px 1.2px at 56% 8%,#BFDBFE 50%,transparent 51%);
     background-size:420px 420px}
  #cv-depth .dust.far{opacity:.3;background-size:260px 260px;filter:blur(.4px)}
  .cv-m{transform-origin:50% 0%;backface-visibility:hidden}
  .cv-m.cv-stage{border-radius:18px;overflow:hidden;transform-origin:50% 50%}
  .stElementContainer:has(> iframe[height="0"]){display:none!important}
  .stMainBlockContainer{padding-bottom:48px!important}
  :root{--cv-tint:29,78,216}
  #cv-depth .glow{transition:background 1.2s ease}
  /* The dock gets its own rail: the app's scrolling area ends above it, so it never sits on top of content. */
  html.cv-has-dock{--cv-rail:calc(68px + env(safe-area-inset-bottom))}
  html.cv-has-dock .stApp [data-testid="stAppViewContainer"]{bottom:var(--cv-rail)!important;height:auto!important}
  html.cv-has-dock [data-testid="stAppViewContainer"] > div,html.cv-has-dock [data-testid="stAppViewContainer"] [data-testid="stMain"]{height:100%!important;max-height:100%!important}
  #cv-anloris{position:fixed;right:max(18px,env(safe-area-inset-right));bottom:calc(11px + env(safe-area-inset-bottom));z-index:999990;
     display:flex;align-items:center;gap:4px;padding:6px;border-radius:999px;background:rgba(255,255,255,.86);
     -webkit-backdrop-filter:saturate(1.4) blur(18px);backdrop-filter:saturate(1.4) blur(18px);
     box-shadow:0 1px 2px rgba(15,23,42,.06),0 12px 32px -8px rgba(15,23,42,.18);font:600 13px/1 Inter,-apple-system,"Segoe UI",sans-serif;
     color:#0F172A;transform:translateY(0);animation:cvDockIn .6s cubic-bezier(.2,.8,.2,1) both}
  #cv-anloris .brand{padding:0 10px 0 8px;letter-spacing:.18em;font-size:11px;color:#475569}
  #cv-anloris a{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 13px;border-radius:999px;color:#0F172A;
     text-decoration:none;transition:background .2s,transform .2s,color .2s;white-space:nowrap}
  #cv-anloris a:hover,#cv-anloris a:focus-visible{background:rgba(var(--cv-tint),.09);color:rgb(var(--cv-tint));transform:translateY(-1px);outline:none}
  #cv-anloris a svg{width:16px;height:16px;flex:none}
  #cv-anloris .short{display:none}
  #cv-anloris a.wa svg{color:#047857}
  #cv-anloris a[aria-disabled=true]{opacity:.45;pointer-events:none}
  @keyframes cvDockIn{from{opacity:0;transform:translateY(14px) scale(.96)}to{opacity:1;transform:none}}
  @media (max-width:760px){html.cv-has-dock{--cv-rail:calc(62px + env(safe-area-inset-bottom))}#cv-anloris{left:10px;right:10px;bottom:calc(8px + env(safe-area-inset-bottom));justify-content:space-between}
     #cv-anloris .brand{display:none}#cv-anloris a{padding:0 10px;font-size:12px}#cv-anloris .long{display:none}#cv-anloris .short{display:inline}}
  @media (prefers-reduced-motion: reduce){#cv-anloris{animation:none}}
  @media (prefers-reduced-motion: reduce){#cv-depth i{transform:none!important}}`;
  D.head.appendChild(css);

  const depth = D.createElement('div');
  depth.id = 'cv-depth';
  depth.innerHTML = '<i class="glow"></i><i class="dust far"></i><i class="dust"></i>';
  D.body.prepend(depth);
  const [glow, far, dust] = depth.children;

  // ANLORIS concierge dock: plain links only (no fetch, no cookies). Unconfigured links stay hidden.
  const CFG = W.__cvDockCfg || {};
  const ico = {
    wa: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.4.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2s.2-1.1.1-1.2-.2-.2-.4-.3z"/></svg>',
    mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/></svg>',
    suite: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/></svg>'};
  const esc = v => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const links = [];
  if (CFG.whatsapp) links.push(`<a class="wa" href="https://wa.me/${esc(CFG.whatsapp)}" target="_blank" rel="noopener noreferrer" aria-label="WhatsApp Direct Concierge">${ico.wa}<span>WhatsApp<span class="long"> Concierge</span></span></a>`);
  if (CFG.email) links.push(`<a class="mail" href="mailto:${esc(CFG.email)}" aria-label="Email Advisor">${ico.mail}<span>Email<span class="long"> Advisor</span></span></a>`);
  if (CFG.portfolio) links.push(`<a class="suite" href="${esc(CFG.portfolio)}" target="_blank" rel="noopener noreferrer" aria-label="Explore ATW. STUDIO and ANLORIS Suite">${ico.suite}<span class="long">Explore ATW. STUDIO &amp; ANLORIS Suite</span><span class="short">Suite</span></a>`);
  if (links.length) {
    const dock = D.createElement('nav');
    dock.id = 'cv-anloris';
    dock.setAttribute('aria-label', 'ANLORIS concierge');
    dock.innerHTML = '<span class="brand">ANLORIS</span>' + links.join('');
    D.body.appendChild(dock);
    D.documentElement.classList.add('cv-has-dock');
  }
  // Ambient accent: a subtle tint that shifts when a new workspace or dataset loads.
  function tint(rgb) { if (rgb) D.documentElement.style.setProperty('--cv-tint', rgb); }
  tint(W.__cvTint);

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
    if (!reduce) {
      glow.style.transform = `translate3d(${mx * -14}px, ${-st * .04 + my * -10}px, 0) scale(${1 + p * .14})`;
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
  const quiet = '.js-plotly-plot,[data-testid="stDataFrame"],[data-testid="stDataFrameResizable"],#cv-depth,#cv-anloris,[data-baseweb]';
  new MutationObserver(muts => {
    if (!muts.some(m => m.target.nodeType === 1 && !m.target.closest(quiet))) return;
    clearTimeout(pending); pending = setTimeout(rescan, 140);
  }).observe(D.body, { childList: true, subtree: true });
  W.__cvMotion = { rescan, tint };
  rescan();
})();
"""

LOADER = """<!doctype html><html><body><script>
(function(){
  try {
    const P = window.parent, D = P.document;
    P.__cvDockCfg = %s; P.__cvTint = %s;
    if (P.__cvMotion) { P.__cvMotion.tint(P.__cvTint); P.__cvMotion.rescan(); return; }
    const s = D.createElement('script');
    s.id = 'cv-motion';
    s.textContent = %s;
    D.head.appendChild(s);
  } catch (e) { /* parent not reachable: the app simply renders without motion */ }
})();
</script></body></html>"""


DEFAULT_EMAIL = "anjalo@anloris.ae"


def dock_config() -> dict:
    """Concierge links. The WhatsApp number and portfolio URL are deployment settings, never guessed:
    a link whose setting is empty is simply not shown."""
    digits = "".join(ch for ch in os.environ.get("ANLORIS_WHATSAPP", "") if ch.isdigit())
    url = os.environ.get("ANLORIS_PORTFOLIO_URL", "").strip()
    return {"whatsapp": digits, "email": os.environ.get("ANLORIS_EMAIL", DEFAULT_EMAIL).strip(),
            "portfolio": url if url.startswith("https://") else ""}


def tint_for(seed: str) -> str:
    """A calm accent derived from the workspace + active data, kept inside the cobalt-to-violet family so it
    never competes with the semantic colours. Returns "r,g,b"."""
    if not seed:
        return "29,78,216"
    h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    hue = 214 + (h % 46)  # 214° cobalt .. 260° indigo
    r, g, b = colorsys.hls_to_rgb(hue / 360, .47, .72)
    return f"{round(r * 255)},{round(g * 255)},{round(b * 255)}"


def install(seed: str = ""):
    """Call once per run, at the top of the page. `seed` (workspace + data digest) shifts the ambient tint."""
    components.html(LOADER % (json.dumps(dock_config()), json.dumps(tint_for(seed)), json.dumps(ENGINE)), height=0)
