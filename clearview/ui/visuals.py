"""Plotly charts and the Three.js cash-flow sculpture."""
from __future__ import annotations

import json

import plotly.graph_objects as go
import streamlit.components.v1 as components

from .theme import COPPER, INK, MUTED, OBSIDIAN, TEAL

LAYOUT = dict(paper_bgcolor=OBSIDIAN, plot_bgcolor=OBSIDIAN, font=dict(color=INK, size=12),
              margin=dict(l=10, r=10, t=36, b=10), hoverlabel=dict(bgcolor="#111518", font_color=INK),
              legend=dict(orientation="h", y=1.08, x=0, font=dict(color=MUTED)))


def _hover(day) -> str:
    lines = [f"{e.label}: {'+' if e.amount > 0 else '−'}{abs(e.amount):,.0f} <span style='color:{MUTED}'>[{e.source} r{e.row}]</span>"
             for e in day.events[:6]]
    if len(day.events) > 6:
        lines.append(f"… {len(day.events) - 6} more")
    return "<br>".join(lines) or "No dated movements"


def forecast_chart(fc, compare=None, frozen: dict | None = None, title: str = "") -> go.Figure:
    fig = go.Figure()
    x = [d.day for d in fc.days]
    y = [float(d.balance) for d in fc.days]
    fig.add_trace(go.Scatter(x=x, y=y, name="Forecast balance", mode="lines+markers", line=dict(color=TEAL, width=3, shape="hv"),
                             marker=dict(size=[8 if d.events else 0 for d in fc.days], color=TEAL),
                             fill="tozeroy", fillcolor="rgba(20,184,166,0.08)",
                             customdata=[_hover(d) for d in fc.days],
                             hovertemplate="%{x|%a %d %b}<br><b>%{y:,.0f} " + fc.currency + "</b><br>%{customdata}<extra></extra>"))
    if compare is not None:
        fig.add_trace(go.Scatter(x=[d.day for d in compare.days], y=[float(d.balance) for d in compare.days],
                                 name="With tested decision", mode="lines", line=dict(color=COPPER, width=2.5, dash="dot", shape="hv"),
                                 customdata=[_hover(d) for d in compare.days],
                                 hovertemplate="%{x|%a %d %b}<br><b>%{y:,.0f}</b> (scenario)<br>%{customdata}<extra></extra>"))
    if frozen:
        fig.add_trace(go.Scatter(x=[d["date"] for d in frozen["days"]], y=[float(d["balance"]) for d in frozen["days"]],
                                 name=f"Frozen {frozen.get('frozen_at', '')[:10]}", mode="lines",
                                 line=dict(color="#9AA7AD", width=1.5, dash="dash", shape="hv")))
    if fc.buffer is not None:
        fig.add_hline(y=float(fc.buffer), line=dict(color=COPPER, width=1.4, dash="dash"),
                      annotation_text=f"Your minimum buffer {fc.buffer:,.0f}", annotation_font_color=COPPER,
                      annotation_position="top left")
    low = fc.low
    fig.add_annotation(x=low.day, y=float(low.balance), text=f"Lowest {low.balance:,.0f}", showarrow=True, arrowcolor=COPPER,
                       font=dict(color=COPPER), ay=36)
    fig.update_layout(**LAYOUT, height=380, title=dict(text=title, font=dict(size=14, color=MUTED)))
    fig.update_xaxes(showgrid=False, color=MUTED)
    fig.update_yaxes(gridcolor="#161b20", color=MUTED, tickformat=",.0f", zeroline=True, zerolinecolor="#2a3138")
    return fig


def margin_sculpture(rows: list[dict], floor: float) -> go.Figure:
    """3D: revenue × cost × computed margin %, one point per job, stems to the floor plane."""
    fig = go.Figure()
    for above in (True, False):
        pts = [r for r in rows if (float(r["margin_pct"]) >= floor) == above]
        if not pts:
            continue
        color = TEAL if above else COPPER
        for r in pts:
            fig.add_trace(go.Scatter3d(x=[float(r["revenue"])] * 2, y=[float(r["cost"])] * 2, z=[floor, float(r["margin_pct"])],
                                       mode="lines", line=dict(color=color, width=4), showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter3d(
            x=[float(r["revenue"]) for r in pts], y=[float(r["cost"]) for r in pts], z=[float(r["margin_pct"]) for r in pts],
            mode="markers", name=f"{'At or above' if above else 'Below'} {floor:g}% floor",
            marker=dict(size=[6 + min(14, float(r['revenue']) / 600) for r in pts], color=color, opacity=.92,
                        line=dict(color="#0b0d0f", width=1)),
            text=[f"{r['reference']} · {r.get('category') or ''}<br>{r['source']} row {r['row']}" for r in pts],
            hovertemplate="%{text}<br>Revenue %{x:,.0f} · Cost %{y:,.0f}<br><b>Margin %{z:.1f}%</b><extra></extra>"))
    xs = [float(r["revenue"]) for r in rows] or [0, 1]
    ys = [float(r["cost"]) for r in rows] or [0, 1]
    fig.add_trace(go.Mesh3d(x=[0, max(xs), max(xs), 0], y=[0, 0, max(ys), max(ys)], z=[floor] * 4, i=[0, 0], j=[1, 2], k=[2, 3],
                            color=COPPER, opacity=.13, hoverinfo="skip", showlegend=False))
    axis = dict(backgroundcolor=OBSIDIAN, gridcolor="#1a2026", color=MUTED, showspikes=False)
    fig.update_layout(**LAYOUT, height=460, scene=dict(xaxis=dict(title="Revenue", **axis), yaxis=dict(title="Cost", **axis),
                                                       zaxis=dict(title="Margin %", **axis), bgcolor=OBSIDIAN,
                                                       camera=dict(eye=dict(x=1.6, y=-1.5, z=.9))))
    return fig


def margin_by_category(rows: list[dict]) -> go.Figure:
    agg: dict[str, list[float]] = {}
    for r in rows:
        a = agg.setdefault(r.get("category") or "Uncategorised", [0.0, 0.0])
        a[0] += float(r["revenue"])
        a[1] += float(r["cost"])
    cats = sorted(agg, key=lambda c: -(agg[c][0] - agg[c][1]))
    fig = go.Figure()
    fig.add_bar(x=cats, y=[agg[c][0] for c in cats], name="Revenue", marker_color=TEAL)
    fig.add_bar(x=cats, y=[agg[c][1] for c in cats], name="Cost (unit × qty)", marker_color=COPPER)
    fig.update_layout(**LAYOUT, height=340, barmode="group")
    fig.update_yaxes(gridcolor="#161b20", tickformat=",.0f")
    return fig


SCULPTURE = r"""
<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#07080A;overflow:hidden;font-family:system-ui,sans-serif}
#c{width:100%;height:100%;display:block;cursor:grab}
#hint{position:absolute;left:14px;bottom:12px;color:#93A1A8;font-size:12px;pointer-events:none;transition:opacity .3s}
#tip{position:absolute;pointer-events:none;background:#0f1316ee;border:1px solid #1f3a37;color:#E8EEF0;font-size:12px;
 padding:7px 9px;border-radius:9px;display:none;max-width:260px;line-height:1.45}
#legend{position:absolute;right:14px;top:12px;color:#93A1A8;font-size:11.5px;text-align:right;line-height:1.7}
#legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 5px -1px 0}
#fallback{position:absolute;inset:0;display:none;align-items:center;justify-content:center;color:#93A1A8;font-size:13px}
#gate{position:absolute;inset:0;display:flex;align-items:flex-end;justify-content:center;padding-bottom:44px;
 background:linear-gradient(transparent 60%,#07080acc);cursor:pointer;color:#E8EEF0;font-size:13px}
#gate span{border:1px solid #14B8A6;border-radius:999px;padding:7px 14px;background:#07080Acc}
</style></head><body>
<canvas id="c"></canvas><div id="tip"></div>
<div id="legend"><span><i style="background:#14B8A6"></i>balance at or above buffer</span><br>
<span><i style="background:#C87D4B"></i>below your buffer</span><br><span><i style="background:#C87D4B55;border:1px solid #C87D4B"></i>buffer plane</span></div>
<div id="hint">Drag to orbit · scroll to zoom · hover a column for the day</div>
<div id="gate"><span>Click to explore the sculpture</span></div>
<div id="fallback">3D view unavailable on this device — the chart above shows the same numbers.</div>
<script type="module">
const DATA = __DATA__;
const fail=()=>{document.getElementById('fallback').style.display='flex';document.getElementById('gate').style.display='none'};
let T; try{ T = await import('https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js'); }catch(e){ fail(); throw e; }
const canvas=document.getElementById('c');
let renderer; try{ renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:false}); }catch(e){ fail(); throw e; }
renderer.setPixelRatio(Math.min(devicePixelRatio,2)); renderer.setClearColor(0x07080A);
const scene=new T.Scene(); scene.fog=new T.Fog(0x07080A,26,60);
const cam=new T.PerspectiveCamera(38,1,.1,200);
scene.add(new T.HemisphereLight(0x9ff5ea,0x120c08,.55));
const key=new T.DirectionalLight(0xffffff,1.25); key.position.set(8,16,10); scene.add(key);
const rim=new T.PointLight(0xC87D4B,40,40); rim.position.set(-10,4,-6); scene.add(rim);
const teal=new T.Color('#14B8A6'), copper=new T.Color('#C87D4B');
const n=DATA.days.length, vals=DATA.days.map(d=>d.balance);
const top=Math.max(...vals, DATA.buffer||0, 1), bottom=Math.min(0,...vals);
const H=9, scale=v=>(v-bottom)/(top-bottom)*H, gap=.62, x0=-(n-1)*gap/2;
const group=new T.Group(); scene.add(group);
const floor=new T.Mesh(new T.CircleGeometry(16,64),new T.MeshStandardMaterial({color:0x0b0d10,roughness:.9,metalness:.1}));
floor.rotation.x=-Math.PI/2; floor.position.y=-.01; group.add(floor);
const cols=[];
DATA.days.forEach((d,i)=>{
  const h=Math.max(.06,scale(d.balance)), below=DATA.buffer!==null && d.balance<DATA.buffer;
  const m=new T.MeshStandardMaterial({color:below?copper:teal,metalness:.55,roughness:.28,emissive:below?copper:teal,emissiveIntensity:.08});
  const col=new T.Mesh(new T.BoxGeometry(.44,1,.44),m); col.scale.y=.001; col.position.set(x0+i*gap,0,0);
  col.userData={d,h}; group.add(col); cols.push(col);
  d.ins.forEach((a,k)=>{const s=new T.Mesh(new T.SphereGeometry(.09+Math.min(.22,a/top*1.4),18,12),new T.MeshStandardMaterial({color:teal,metalness:.3,roughness:.4}));
    s.position.set(x0+i*gap,h+.5+k*.45,.9); s.userData={d}; group.add(s); cols.push(s);});
  d.outs.forEach((a,k)=>{const s=new T.Mesh(new T.OctahedronGeometry(.1+Math.min(.24,a/top*1.4)),new T.MeshStandardMaterial({color:copper,metalness:.6,roughness:.3}));
    s.position.set(x0+i*gap,.35+k*.45,-.9); s.userData={d}; group.add(s); cols.push(s);});
});
if(DATA.buffer!==null){
  const plane=new T.Mesh(new T.PlaneGeometry(n*gap+1.2,3.2),new T.MeshStandardMaterial({color:copper,transparent:true,opacity:.16,side:T.DoubleSide,metalness:.2,roughness:.6}));
  plane.rotation.x=-Math.PI/2; plane.position.y=scale(DATA.buffer); group.add(plane);
  const edge=new T.LineSegments(new T.EdgesGeometry(plane.geometry),new T.LineBasicMaterial({color:copper}));
  edge.rotation.copy(plane.rotation); edge.position.copy(plane.position); group.add(edge);
}
let theta=-.55, phi=.38, dist=Math.max(24,n*gap*1.65), targetDist=dist, active=false, dragging=false, px=0, py=0;
const gate=document.getElementById('gate'), hint=document.getElementById('hint');
gate.onclick=()=>{active=true;gate.style.display='none'};
document.addEventListener('mouseleave',()=>{active=false;gate.style.display='flex';tip.style.display='none'});
canvas.addEventListener('wheel',e=>{if(!active)return;e.preventDefault();targetDist=Math.min(60,Math.max(7,targetDist*(1+Math.sign(e.deltaY)*.09)))},{passive:false});
canvas.addEventListener('pointerdown',e=>{dragging=true;px=e.clientX;py=e.clientY;canvas.setPointerCapture(e.pointerId);canvas.style.cursor='grabbing'});
canvas.addEventListener('pointerup',()=>{dragging=false;canvas.style.cursor='grab'});
const ray=new T.Raycaster(), mouse=new T.Vector2(), tip=document.getElementById('tip');
canvas.addEventListener('pointermove',e=>{
  if(dragging){theta-=(e.clientX-px)*.006;phi=Math.min(1.25,Math.max(.08,phi+(e.clientY-py)*.005));px=e.clientX;py=e.clientY;hint.style.opacity=0;return;}
  const r=canvas.getBoundingClientRect(); mouse.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);
  ray.setFromCamera(mouse,cam); const hit=ray.intersectObjects(cols)[0];
  if(hit){const d=hit.object.userData.d; tip.style.display='block'; tip.style.left=(e.clientX-r.left+14)+'px'; tip.style.top=(e.clientY-r.top+10)+'px';
    tip.innerHTML=`<b>${d.label}</b><br>Balance ${DATA.currency} ${d.balance.toLocaleString('en-GB',{maximumFractionDigits:0})}`+
      (d.events.length?'<br>'+d.events.slice(0,5).map(x=>x.replace(/[<>&]/g,'')).join('<br>'):'');}
  else tip.style.display='none';
});
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches; const t0=performance.now();
function resize(){const w=innerWidth,h=innerHeight;renderer.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix()}
addEventListener('resize',resize); resize();
let visible=true; new IntersectionObserver(es=>{visible=es[0].isIntersecting}).observe(canvas);
function frame(t){
  requestAnimationFrame(frame); if(!visible)return;
  const k=reduced?1:Math.min(1,(t-t0)/1600);
  cols.forEach((c,i)=>{ if(c.userData.h){ const e=Math.min(1,Math.max(0,k*1.6-i/n*.6)); const s=1-Math.pow(1-e,3); c.scale.y=Math.max(.001,c.userData.h*s); c.position.y=c.scale.y/2; } });
  if(!dragging&&!active&&!reduced) theta+=.0009;
  dist+=(targetDist-dist)*.12;
  cam.position.set(Math.sin(theta)*Math.cos(phi)*dist, Math.sin(phi)*dist+H*.35, Math.cos(theta)*Math.cos(phi)*dist);
  cam.lookAt(0,H*.32,0); renderer.render(scene,cam);
}
requestAnimationFrame(frame);
</script></body></html>
"""


def sculpture(fc, height: int = 430):
    days = []
    for d in fc.days:
        days.append({"label": d.day.strftime("%a %d %b"), "balance": float(d.balance),
                     "ins": [float(e.amount) for e in d.events if e.amount > 0],
                     "outs": [float(-e.amount) for e in d.events if e.amount < 0],
                     "events": [f"{e.label} {'+' if e.amount > 0 else '−'}{abs(e.amount):,.0f} (row {e.row})" for e in d.events]})
    data = {"days": days, "buffer": None if fc.buffer is None else float(fc.buffer), "currency": fc.currency}
    components.html(SCULPTURE.replace("__DATA__", json.dumps(data).replace("</", "<\\/")), height=height)
