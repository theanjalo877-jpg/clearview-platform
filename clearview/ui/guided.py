"""The guided path a busy owner follows: drop the Excel → set cash & payment cycle → read the executive answer."""
from __future__ import annotations

import streamlit as st

from ..verdict import aed
from .theme import count, esc

STEPS = (("Step 1: Drop Your Excel", "Any Zoho, QuickBooks, Sage or Tally export"),
         ("Step 2: Set Cash & Payment Cycle", "Today's bank balance and how customers pay"),
         ("Step 3: Executive Decision Desk", "Profit vs cash timing, in plain words"))


def progress(now: int, done: set[int] | None = None) -> None:
    """3-step guided progress bar. `now` is 1–3; `done` the steps already complete."""
    done = done or set()
    cells = []
    for i, (title, sub) in enumerate(STEPS, 1):
        cls = "done" if i in done else ("now" if i == now else "")
        mark = "✓" if i in done else str(i)
        cells.append(f'<div class="s {cls}"><span class="dot">{mark}</span><div><b>{esc(title)}</b>'
                     f'<small>{esc(sub)}</small></div></div>')
    st.markdown(f'<div class="cv-progress" role="list" aria-label="Guided steps">{"".join(cells)}</div>',
                unsafe_allow_html=True)


def steps_done(ws: dict, has_data: bool) -> set[int]:
    done = set()
    if has_data:
        done.add(1)
    s = ws.get("settings_json") or {}
    if ws.get("opening_balance") is not None and s.get("collection_cycle"):
        done.add(2)
    return done


def _rows(items: list[dict]) -> str:
    out = []
    for i in items:
        value = "—" if i.get("value") is None else aed(i["value"])
        out.append(f'<div class="r"><span>{esc(i["label"])}<small>{esc(i.get("source", ""))}</small></span>'
                   f'<b>{esc(value)}</b></div>')
    return "".join(out)


def trust_panel(v) -> str:
    """Confirmed file figures · your inputs · cycle timing assumptions (HTML)."""
    facts = _rows(v.confirmed) or '<div class="t">No figures confirmed from a file yet.</div>'
    inputs = _rows(v.inputs)
    assumptions = "".join(f'<div class="t"><b>{esc(a["label"])}</b> — {esc(a["text"])}</div>' for a in v.assumptions) or (
        '<div class="t">None. Every timing shown comes from dates written in your file.</div>')
    return (f'<div class="cv-trust"><div class="g f"><h5>Confirmed file figures</h5>{facts}</div>'
            f'<div class="g i"><h5>Your inputs</h5>{inputs}</div>'
            f'<div class="g a"><h5>Cycle timing assumptions</h5>{assumptions}</div></div>')


def verdict_card(v) -> None:
    if v is None:
        return
    profit_cls = "cr" if v.profit is not None and v.profit < 0 else "em"
    profit = count(v.profit, sign=True) if v.profit is not None else "Not yet known"
    profit_d = (f"{esc(v.profit_status)} · {v.margin_pct}% margin on {esc(aed(v.revenue))} revenue" if v.revenue and v.margin_pct is not None
                else esc(v.profit_source or "Add a P&L or job-costing sheet"))
    awaiting = count(v.awaiting) if v.awaiting else "—"
    if v.awaiting:
        timing_d = f"Awaiting {esc(v.awaiting_note)}" + (" · dates from your file" if v.awaiting_dated else
                                                         " · timing is a cycle assumption (see below)")
    else:
        timing_d = "No open claims or pending amounts confirmed yet"
    if v.buffer is not None:
        timing_d += f" · keep a {esc(aed(v.buffer))} buffer" + (" for upcoming payroll" if v.payroll else "")
    st.markdown(
        f'<div class="cv-verdict hero {esc(v.tone)}" data-testid="cv-verdict"><div class="k">Executive verdict</div>'
        f'<h3>{esc(v.headline)}</h3><div class="pair">'
        f'<div class="cell"><div class="l">{esc(v.profit_label)}</div><div class="n {profit_cls}">{profit}</div>'
        f'<div class="d">{profit_d}</div></div>'
        f'<div class="cell"><div class="l">Cash timing</div><div class="n vi">{awaiting}</div><div class="d">{timing_d}</div></div>'
        f'</div>{month_strip(v)}<div class="line">{esc(v.summary)}</div>{trust_panel(v)}</div>', unsafe_allow_html=True)


def month_strip(v) -> str:
    """A month in cash terms (from the P&L): what leaves the bank, and how much waits on insurers or credit
    customers. Empty when the file does not give a P&L period."""
    if v is None or v.cash_out_month is None:
        return ""
    cells = [("Cash out each month", count(v.cash_out_month), "", "Costs paid in cash, from the P&L (depreciation and "
              "provisions left out)" + (f" · payroll {aed(v.payroll)}" if v.payroll else ""))]
    if v.cash_gap_month:
        cells.append(("Covered by later payments", count(v.cash_gap_month), "alert",
                      f"Each month this much of the costs is paid before insurers or credit customers settle "
                      f"(about {v.cycle_days} days). Keep at least this in the bank, or a facility ready."))
    return '<div class="cv-month">' + "".join(
        f'<div class="m {c}"><div class="l">{esc(t)}</div><div class="n">{n}</div><div class="d">{esc(d)}</div></div>'
        for t, n, c, d in cells) + "</div>"
