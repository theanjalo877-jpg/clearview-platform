"""The file's own tables, in the file's own words.

Every names-and-numbers table ClearView found (income by department, revenue by doctor, sales by branch …) is
shown with its own title and column headings — never a heading the file does not have. Totals are added up by
ClearView and checked against the file's own total line. These tables explain the business; they are never
added to profit or cash, so nothing is counted twice.
"""
from __future__ import annotations

from decimal import Decimal

import streamlit as st

from .. import breakdown
from .theme import esc, table

ZERO = Decimal(0)


def _n(v) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:       # noqa: BLE001 - a stored value that is not a number is shown as unknown
        return None


def _fmt(v: Decimal | None, kind: str = "money") -> str:
    if v is None:
        return "Unknown"
    if kind == "ratio":
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{v:,.0f}"


def summary(meta: dict, recs: list) -> dict:
    """Plain figures for one table: per-measure totals, per-group totals of the main measure, the headline."""
    measures = meta.get("measures", [])
    main = meta.get("main")
    kinds = {m["name"]: m["kind"] for m in measures}
    totals = {m["name"]: sum((_n(r.values.get("m:" + m["name"])) or ZERO for r in recs), ZERO).quantize(Decimal("0.01"))
              for m in measures if m["kind"] != "ratio"}
    key = "group" if meta.get("group") else "label"
    by: dict[str, Decimal] = {}
    if main:
        for r in recs:
            name = r.values.get(key) or r.values.get("label") or ""
            by[name] = by.get(name, ZERO) + (_n(r.values.get("m:" + main)) or ZERO)
    ranked = sorted(by.items(), key=lambda kv: kv[1], reverse=True)
    total = totals.get(main) if main else None
    headline = ""
    if ranked and total and total > 0:
        top, amount = ranked[0]
        share = amount / total * 100
        what = meta.get("group") or meta.get("item")
        headline = (f"Largest {what}: {top} — {_fmt(amount)} of {_fmt(total)} '{main}' ({share:.0f}%).")
        if len(ranked) >= 3:
            top3 = sum((a for _, a in ranked[:3]), ZERO) / total * 100
            headline += f" The top 3 make up {top3:.0f}%."
        if share >= 40 and len(ranked) >= 3:
            headline += " A large share depends on one name — worth watching."
    return {"totals": totals, "kinds": kinds, "ranked": ranked, "total": total, "headline": headline,
            "key": meta.get("group") or meta.get("item")}


def _bars(ranked: list[tuple[str, Decimal]], total: Decimal, limit: int = 8) -> str:
    if not ranked or not total or total <= 0:
        return ""
    shown = ranked[:limit]
    rest = sum((a for _, a in ranked[limit:]), ZERO)
    if rest:
        shown = shown + [(f"{len(ranked) - limit} others", rest)]
    peak = max(a for _, a in shown) or Decimal(1)
    rows = "".join(
        f'<div class="b"><span class="nm">{esc(name)}</span><span class="tr"><i style="width:{max(1.5, float(a / peak * 100)):.1f}%"></i>'
        f'</span><span class="v">{_fmt(a)}</span><span class="p">{float(a / total * 100):.0f}%</span></div>'
        for name, a in shown)
    return f'<div class="cv-bars">{rows}</div>'


def render(data: dict) -> None:
    tabs = breakdown.tables(data.get("breakdowns"))
    if not tabs:
        return
    st.markdown("### Your tables, as written")
    st.caption("Each table below uses only the headings in your file. ClearView adds the lines itself and checks the "
               "result against the file's own total line. These tables explain where the money comes from; they are "
               "not added to profit or cash, so nothing is counted twice.")
    for meta, recs in tabs:
        if not recs:
            continue
        s = summary(meta, recs)
        title = meta.get("title") or meta.get("sheet") or "Table"
        rows = [r.row for r in recs]
        where = f"{meta.get('file', '')} · sheet '{meta.get('sheet', '')}' · rows {min(rows)}–{max(rows)}"
        chips = []
        for c in meta.get("checks", []):
            if c["ok"]:
                chips.append(f'<span class="ok">✓ {esc(c["measure"])} matches the file\'s total ({_fmt(_n(c["stated"]))}, row {c["row"]})</span>')
            else:
                chips.append(f'<span class="bad">✗ {esc(c["measure"])}: lines add up to {_fmt(_n(c["sum"]))}, '
                             f'the file\'s total line (row {c["row"]}) says {_fmt(_n(c["stated"]))}</span>')
        totals = "".join(f'<div class="t"><div class="l">{esc(k)}</div><div class="n">{_fmt(v)}</div></div>'
                         for k, v in s["totals"].items())
        st.markdown(
            f'<div class="cv-bd"><div class="h"><b>{esc(title)}</b><span class="src">{esc(where)}</span></div>'
            + (f'<div class="chips">{"".join(chips)}</div>' if chips else "")
            + (f'<div class="hl">{esc(s["headline"])}</div>' if s["headline"] else "")
            + (f'<div class="tots">{totals}</div>' if totals else "")
            + (f'<div class="by">By {esc(s["key"])} — \'{esc(meta.get("main"))}\'</div>' + _bars(s["ranked"], s["total"])
               if s["ranked"] and s["total"] else "")
            + "</div>", unsafe_allow_html=True)
        cols = {"_row": "Row", "label": meta["item"]}
        if meta.get("group"):
            cols["group"] = meta["group"]
        for a in meta.get("attrs", []):
            cols["a:" + a] = a
        for m in meta.get("measures", []):
            cols["m:" + m["name"]] = m["name"]
        with st.expander(f"All {len(recs)} lines of '{title}' (ratios are per line and never added up)"):
            table([{**r.values, "_row": r.row} for r in recs], cols)
            for note in meta.get("notes", []):
                st.caption(note)
