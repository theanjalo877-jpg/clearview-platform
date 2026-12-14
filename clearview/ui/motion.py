"""Zoom-to-parallax for every page: each section rises and zooms into place as it scrolls into view, over a
layered depth backdrop that drifts at different speeds. Runs once in the page itself (not in an iframe) so it
survives reruns; honours prefers-reduced-motion and settles every section to `transform: none` when idle, so
fullscreen tables, dropdowns and tooltips behave exactly as without it."""
from __future__ import annotations

import colorsys
import hashlib
import json
import os
from urllib.parse import quote

import streamlit.components.v1 as components

ENGINE = r"""
(function () {
  const W = window, D = document;
  if (W.__cvMotion) { W.__cvMotion.rescan(); return; }
  const reduce = W.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const css = D.createElement('style');
  css.id = 'cv-motion-css';
  css.textContent = `
  body{background:#EEF2F6}
  .stApp{background:transparent!important}
  #cv-depth{position:fixed;inset:0;z-index:-1;pointer-events:none;overflow:hidden;background:#EEF2F6}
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
  .stMainBlockContainer{padding-bottom:140px!important}
  :root{--cv-tint:29,78,216}
  #cv-depth .glow{transition:background 1.2s ease}
  /* ATW. STUDIO contact dock, as on the portfolio: the standing figure (the portfolio's own three frames, cross-faded on the
     same 7 s cycle: look, point across, point up the column) beside a column of Email, LinkedIn, WhatsApp and ATW. buttons (narrow enough for the desktop gutter).
     Fixed at bottom 76px / right 20px, clear of Streamlit Cloud's "Manage app" button (bottom-right, ~16px). */
  #cv-dock{position:fixed;right:max(20px,env(safe-area-inset-right));bottom:calc(76px + env(safe-area-inset-bottom));z-index:9999;
     display:flex;align-items:flex-end;gap:4px;animation:cvDockIn .6s cubic-bezier(.2,.8,.2,1) backwards;transition:opacity .3s}
  #cv-dock .guide{position:relative;flex:0 0 54px;width:54px;height:68px;pointer-events:none;filter:drop-shadow(0 3px 5px rgba(12,23,23,.59))}
  #cv-dock .guide img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;object-position:right bottom;opacity:0}
  #cv-dock .guide img:first-child{opacity:1}
  @media (prefers-reduced-motion: no-preference){
    #cv-dock .guide img{animation:cvContactEmail 7s infinite both;transform-origin:50% 94%}
    #cv-dock .guide img:first-child{animation-name:cvContactLook}
    #cv-dock .guide img:nth-child(3){animation-name:cvContactWhatsapp}}
  @keyframes cvContactLook{0%,18%,84%,100%{opacity:1;transform:rotate(-1deg)}23%,79%{opacity:0;transform:rotate(2deg)}}
  @keyframes cvContactEmail{0%,18%,51%,100%{opacity:0;transform:rotate(0)}23%,46%{opacity:1;transform:rotate(2deg)}}
  @keyframes cvContactWhatsapp{0%,46%,84%,100%{opacity:0;transform:rotate(0)}51%,79%{opacity:1;transform:rotate(2deg)}}
  #cv-dock .pill{display:flex;flex-direction:column;align-items:center;gap:6px;padding:6px;border-radius:999px;
     background:linear-gradient(135deg,#0F172A,#131C31);box-shadow:0 0 0 1px rgba(148,163,184,.22),0 18px 40px -12px rgba(2,6,23,.55)}
  #cv-dock a{position:relative;width:38px;height:38px;border-radius:50%;display:grid;place-items:center;color:#E2E8F0;text-decoration:none;
     background:rgba(255,255,255,.06);transition:background .2s,transform .2s,color .2s}
  #cv-dock a:hover,#cv-dock a:focus-visible{background:rgba(52,211,153,.18);color:#fff;transform:scale(1.08);outline:none}
  #cv-dock a svg{width:18px;height:18px}
  #cv-dock a.mail svg{color:#7DD3FC} #cv-dock a.li svg{color:#60A5FA} #cv-dock a.wa svg{color:#34D399}
  #cv-dock a.atw{font:800 11px/1 Sora,Inter,sans-serif;letter-spacing:-.02em;color:#FBBF24}
  #cv-dock .lab{position:absolute;right:calc(100% + 10px);top:50%;transform:translate(6px,-50%);opacity:0;pointer-events:none;white-space:nowrap;
     padding:8px 11px;border-radius:10px;background:#0F172A;color:#F8FAFC;font:600 12.5px/1 Inter,sans-serif;letter-spacing:0;
     box-shadow:0 10px 24px -8px rgba(2,6,23,.6);transition:opacity .18s,transform .18s}
  #cv-dock a:hover .lab,#cv-dock a:focus-visible .lab{opacity:1;transform:translate(0,-50%)}
  #cv-dock.dim{opacity:.35} #cv-dock.dim:hover{opacity:1}
  @keyframes cvDockIn{from{opacity:0;transform:translateY(14px) scale(.96)}to{opacity:1;transform:none}}
  /* "← ATW. STUDIO": the way back to the portfolio, in Streamlit's top bar (left side, which the toolbar leaves free). */
  #cv-atw-back{position:fixed;top:12px;left:max(16px,env(safe-area-inset-left));z-index:999991;display:inline-flex;align-items:center;gap:9px;
     height:36px;padding:0 16px 0 13px;border-radius:999px;background:linear-gradient(135deg,#0F172A,#1E293B);color:#F8FAFC!important;
     text-decoration:none!important;font:700 12.5px/1 Sora,Inter,sans-serif;letter-spacing:.12em;white-space:nowrap;
     box-shadow:0 0 0 1px rgba(251,191,36,.5),0 10px 24px -10px rgba(2,6,23,.6);transition:transform .2s,box-shadow .2s}
  #cv-atw-back .ar{color:#FBBF24;font-size:15px;letter-spacing:0;transition:transform .2s}
  #cv-atw-back b{color:#FBBF24;font-weight:800}
  #cv-atw-back:hover,#cv-atw-back:focus-visible{transform:translateY(-1px);outline:none;box-shadow:0 0 0 1.5px #FBBF24,0 14px 28px -10px rgba(2,6,23,.7)}
  #cv-atw-back:hover .ar,#cv-atw-back:focus-visible .ar{transform:translateX(-3px)}
  @media (max-width:760px){#cv-dock{right:12px}#cv-dock .pill{padding:5px;gap:4px}#cv-dock a{width:34px;height:34px}
     #cv-dock .guide{flex-basis:39px;width:39px;height:52px}
     #cv-atw-back{top:10px;height:32px;padding:0 13px 0 11px;font-size:11.5px}}
  @media (prefers-reduced-motion: reduce){#cv-dock{animation:none}}
  @media (prefers-reduced-motion: reduce){#cv-depth i{transform:none!important}}`;
  D.head.appendChild(css);

  const depth = D.createElement('div');
  depth.id = 'cv-depth';
  depth.innerHTML = '<i class="glow"></i><i class="dust far"></i><i class="dust"></i>';
  D.body.prepend(depth);
  const [glow, far, dust] = depth.children;

  // ATW. STUDIO contact dock and portfolio return pill: plain links only (no fetch, no cookies).
  const CFG = W.__cvDockCfg || {};
  const ico = {
    mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/></svg>',
    li: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zM3 9.75h4V21H3zM9.5 9.75h3.8v1.6h.06c.53-1 1.83-2.05 3.77-2.05 4.03 0 4.77 2.65 4.77 6.1V21h-4v-4.9c0-1.17-.02-2.68-1.63-2.68-1.64 0-1.89 1.28-1.89 2.6V21h-4z"/></svg>',
    wa: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.4.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2s.2-1.1.1-1.2-.2-.2-.4-.3z"/></svg>'};
  // The portfolio's standing figure, served from the app's static folder: look, point across to the lower buttons, then up the
  // column (the up pose is the portfolio's pointing frame with the arm raised 45° at the shoulder).
  const guide = '<span class="guide" aria-hidden="true">' + ['look', 'whatsapp', 'point-up']
    .map(n => `<img src="./app/static/atw/contact-${n}.webp" alt="" width="202" height="260" decoding="async">`).join('') + '</span>';
  const esc = v => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const safe = u => /^(https:\/\/|mailto:)/.test(String(u || '')) ? esc(u) : '';
  const links = [];
  if (safe(CFG.email)) links.push(`<a class="mail" href="${safe(CFG.email)}" aria-label="Email Anjalo">${ico.mail}<span class="lab">Email</span></a>`);
  if (safe(CFG.linkedin)) links.push(`<a class="li" href="${safe(CFG.linkedin)}" target="_blank" rel="noopener noreferrer" aria-label="LinkedIn">${ico.li}<span class="lab">LinkedIn</span></a>`);
  if (safe(CFG.whatsapp)) links.push(`<a class="wa" href="${safe(CFG.whatsapp)}" target="_blank" rel="noopener noreferrer" aria-label="WhatsApp">${ico.wa}<span class="lab">WhatsApp</span></a>`);
  if (safe(CFG.portfolio)) links.push(`<a class="atw" href="${safe(CFG.portfolio)}" target="_blank" rel="noopener noreferrer" aria-label="ATW. STUDIO portfolio">ATW.<span class="lab">ATW. STUDIO portfolio</span></a>`);
  if (links.length) {
    const dock = D.createElement('nav');
    dock.id = 'cv-dock';
    dock.setAttribute('aria-label', 'Contact ATW. STUDIO');
    dock.innerHTML = guide + '<span class="pill">' + links.join('') + '</span>';
    D.body.appendChild(dock);
  }
  if (safe(CFG.back)) {
    const back = D.createElement('a');
    back.id = 'cv-atw-back';
    back.href = CFG.back; back.target = '_top'; back.rel = 'noopener';
    back.setAttribute('aria-label', 'Back to the ATW. STUDIO portfolio');
    back.innerHTML = '<span class="ar" aria-hidden="true">←</span><span><b>ATW.</b> STUDIO</span>';
    // Leave the whole tab for the portfolio. Where the host frame forbids that, open it in a new tab instead.
    back.addEventListener('click', e => {
      if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;  // new-tab / new-window clicks work as usual
      e.preventDefault();
      try { W.top.location.assign(back.href); } catch (err) { W.open(back.href, '_blank', 'noopener'); }
    });
    D.body.appendChild(back);
  }
  // Ambient accent: a subtle tint that shifts when a new workspace or dataset loads.
  function tint(rgb) { if (rgb) D.documentElement.style.setProperty('--cv-tint', rgb); }
  tint(W.__cvTint);

  const PIN_MARK = 'id="cv-' + 'scrolly"';
  const mobile = () => W.innerWidth < 760;
  let items = [], scroller = null, ticking = false, mx = 0, my = 0, dead = false;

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
  // Money figures count up once when they first appear (final text is already in the HTML).
  function countUp() {
    D.querySelectorAll('.cv-count:not([data-cv-done])').forEach(el => {
      el.dataset.cvDone = '1';
      if (reduce) return;
      const v = +el.dataset.v, cur = el.dataset.c || 'AED', plus = el.dataset.s === '1', final = el.textContent, t0 = performance.now();
      const fmt = x => (x < 0 ? '−' : plus && x > 0 ? '+' : '') + cur + ' ' + Math.round(Math.abs(x)).toLocaleString('en-US');
      (function step(now) { const k = Math.min(1, (now - t0) / 1100), e = 1 - Math.pow(1 - k, 4);
        el.textContent = k < 1 ? fmt(v * e) : final; if (k < 1) W.requestAnimationFrame(step); })(t0);
    });
  }
  // The dock fades only while page content actually passes under it (it stays crisp over empty space).
  function dockGuard() {
    const dock = D.getElementById('cv-dock');
    if (!dock) return;
    const d = dock.getBoundingClientRect();
    let hit = false;
    for (const el of D.querySelectorAll('[data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]')) {
      if (el.offsetHeight < 4) continue;
      const r = el.getBoundingClientRect();
      if (r.left < d.right && d.left < r.right && r.top < d.bottom && d.top < r.bottom) { hit = true; break; }
    }
    dock.classList.toggle('dim', hit);
  }
  function rescan() {
    if (dead) return;
    countUp(); dockGuard();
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
    if (dead) return;
    const vh = W.innerHeight, amp = mobile() ? .6 : 1;
    const st = scroller ? scroller.scrollTop : 0;
    const total = scroller ? Math.max(1, scroller.scrollHeight - scroller.clientHeight) : 1;
    const p = Math.min(1, st / total);
    dockGuard();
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
  const onResize = () => rescan();
  const onMove = e => { mx = e.clientX / W.innerWidth - .5; my = e.clientY / W.innerHeight - .5; schedule(); };
  W.addEventListener('resize', onResize, { passive: true });
  W.addEventListener('pointermove', onMove, { passive: true });
  let pending = 0;
  const quiet = '.js-plotly-plot,[data-testid="stDataFrame"],[data-testid="stDataFrameResizable"],#cv-depth,#cv-dock,#cv-atw-back,[data-baseweb]';
  const mo = new MutationObserver(muts => {
    if (!muts.some(m => m.target.nodeType === 1 && !m.target.closest(quiet))) return;
    clearTimeout(pending); pending = setTimeout(rescan, 140);
  });
  mo.observe(D.body, { childList: true, subtree: true });
  // A redeploy does not reload an open tab, so the loader tears this engine down when a newer one arrives.
  function destroy() {
    dead = true; mo.disconnect(); clearTimeout(pending);
    D.removeEventListener('scroll', schedule, { capture: true });
    W.removeEventListener('resize', onResize); W.removeEventListener('pointermove', onMove);
    items.forEach(i => { i.el.classList.remove('cv-m', 'cv-stage'); i.el.style.transform = ''; i.el.style.opacity = ''; i.el.style.willChange = ''; i.el.style.filter = ''; });
    items = [];
    [css, depth, D.getElementById('cv-dock'), D.getElementById('cv-atw-back'), D.getElementById('cv-motion')].forEach(e => e && e.remove());
    delete W.__cvMotion;
  }
  W.__cvMotion = { rescan, tint, destroy, ver: W.__cvMotionWant };
  rescan();
})();
"""

LOADER = """<!doctype html><html><body><script>
(function(){
  try {
    const P = window.parent, D = P.document;
    P.__cvDockCfg = %s; P.__cvTint = %s;
    const want = %s, M = P.__cvMotion;
    if (M && M.ver === want) { M.tint(P.__cvTint); M.rescan(); return; }
    if (M) {
      // An older engine from before a redeploy is still running in this tab: replace it.
      if (typeof M.destroy === 'function') M.destroy();
      else {
        // Engines older than this mechanism cannot be torn down cleanly: reload the tab once for this version.
        const key = 'cv-motion-reload:' + want;
        let tried = true; try { tried = !!P.sessionStorage.getItem(key); if (!tried) P.sessionStorage.setItem(key, '1'); } catch (e) {}
        if (!tried) { P.location.reload(); return; }
        D.querySelectorAll('#cv-motion-css,#cv-depth,#cv-motion,nav[id^="cv-"],#cv-atw-back').forEach(e => e.remove());
        delete P.__cvMotion;
      }
    }
    P.__cvMotionWant = want;
    const s = D.createElement('script');
    s.id = 'cv-motion';
    s.textContent = %s;
    D.head.appendChild(s);
  } catch (e) { /* parent not reachable: the app simply renders without motion */ }
})();
</script></body></html>"""


EMAIL = "anjalotwilson@gmail.com"
LINKEDIN = "https://www.linkedin.com/in/anjalo-theophine-wilson/"
PORTFOLIO = "https://atwstudio.streamlit.app/"
PORTFOLIO_RETURN = "https://atwstudio.streamlit.app/?work=web"
WHATSAPP_TEXT = "Hi Anjalo, I explored ClearView"


def whatsapp_link() -> str:
    """With a real number in ATW_WHATSAPP the chat opens straight to it; without one, WhatsApp opens with the message
    ready and the visitor picks the chat. A number is never guessed."""
    digits = "".join(ch for ch in os.environ.get("ATW_WHATSAPP", "") if ch.isdigit())
    text = quote(WHATSAPP_TEXT)
    if 8 <= len(digits) <= 15:
        return f"https://wa.me/{digits}?text={text}"
    return f"https://api.whatsapp.com/send?text={text}"


def dock_config() -> dict:
    """Links for the ATW. STUDIO contact dock and the portfolio return pill."""
    return {"email": f"mailto:{EMAIL}", "linkedin": LINKEDIN, "whatsapp": whatsapp_link(), "portfolio": PORTFOLIO,
            "back": PORTFOLIO_RETURN}


def tint_for(seed: str) -> str:
    """A calm accent derived from the workspace + active data, kept inside the cobalt-to-violet family so it
    never competes with the semantic colours. Returns "r,g,b"."""
    if not seed:
        return "29,78,216"
    h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    hue = 214 + (h % 46)  # 214° cobalt .. 260° indigo
    r, g, b = colorsys.hls_to_rgb(hue / 360, .47, .72)
    return f"{round(r * 255)},{round(g * 255)},{round(b * 255)}"


ENGINE_VERSION = hashlib.sha256(ENGINE.encode()).hexdigest()[:12]


def install(seed: str = ""):
    """Call once per run, at the top of the page. `seed` (workspace + data digest) shifts the ambient tint."""
    components.html(LOADER % (json.dumps(dock_config()), json.dumps(tint_for(seed)), json.dumps(ENGINE_VERSION), json.dumps(ENGINE)), height=0)
