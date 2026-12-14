"""Management PDF, Excel workbook and JSON export of the Weekly Decision Desk.

Every export states: report date (Asia/Dubai), currency, source file/sheet/rows, assumptions, excluded rows
and the data-limitation disclosure. Exports are generated from the desk; they never modify an upload.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

from .desk import Desk
from .kpi import money

DUBAI = ZoneInfo("Asia/Dubai")
DISCLOSURE = [
    "Figures are calculated only from the sheets and columns a person confirmed in ClearView. Nothing is inferred.",
    "Rows with missing, unreadable or contradictory values are excluded and listed; they are unknown, not zero.",
    "Amounts in other currencies are not converted and are not included in AED totals.",
    "The cash forecast is an estimate based on due dates and planned movements; real payment timing will differ.",
    "Scenarios are hypothetical and never change the uploaded workbook or the verified data.",
    "This report supports a decision; it is not accounting advice, an audit, or a guarantee. The owner decides.",
]


def safe_cell(value):
    """Stop spreadsheet formula injection in exported text."""
    if value is None:
        return ""
    if isinstance(value, (int, float, Decimal)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _plain(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def stamp() -> str:
    return datetime.now(DUBAI).strftime("%d %b %Y, %H:%M (Asia/Dubai)")


def to_json(desk: Desk, workspace_name: str, scenarios: list[dict] | None = None, signoff: dict | None = None) -> bytes:
    payload = {
        "report": "ClearView Weekly Decision Desk", "workspace": workspace_name, "generated": stamp(),
        "as_of": desk.as_of.isoformat(), "currency": desk.settings["base_currency"], "desk_sha256": desk.digest(),
        "settings": desk.settings, "sources": desk.sources, "completeness": _plain(desk.completeness.__dict__),
        "kpis": {k: v.to_json() for k, v in desk.kpis.items()},
        "actions": [a.text for a in desk.actions], "data_gaps": desk.gaps,
        "forecast": None if desk.forecast is None else {
            "opening": str(desk.forecast.opening), "buffer": None if desk.forecast.buffer is None else str(desk.forecast.buffer),
            "days": [{"date": d.day.isoformat(), "balance": str(d.balance),
                      "events": [{"label": e.label, "amount": str(e.amount), "source": e.source, "row": e.row} for e in d.events]}
                     for d in desk.forecast.days],
            "left_out": _plain(desk.forecast.left_out), "assumptions": desk.forecast.assumptions},
        "scenarios": _plain(scenarios or []), "signoff": _plain(signoff), "disclosure": DISCLOSURE,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str).encode()


def to_excel(desk: Desk, workspace_name: str, scenarios: list[dict] | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    cur = desk.settings["base_currency"]
    wb = Workbook()
    bold, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F766E")

    def sheet(title, headers, rows, first=False, widths=None):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append([safe_cell(h) for h in headers])
        for c in ws[1]:
            c.font, c.fill = bold, head_fill
        for r in rows:
            ws.append([safe_cell(v) for v in r])
        for i, w in enumerate(widths or [], start=1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = w
        ws.freeze_panes = "A2"
        return ws

    sheet("Summary", ["Item", "Value", "Notes"], [
        ["Workspace", workspace_name, ""], ["Report generated", stamp(), ""], ["As of", desk.as_of, ""],
        ["Currency", cur, "Other currencies are not converted"], ["Data completeness", f"{desk.completeness.pct}%", desk.completeness.badge()],
        ["Desk fingerprint (SHA-256)", desk.digest(), "Matches the fingerprint recorded at sign-off"],
        *[[k.title, k.value if k.value is None or k.unit != cur else float(k.value), f"{k.unit} · {k.headline}"] for k in desk.kpis.values()],
        *[["Action", a.text, ""] for a in desk.actions],
        *[["Data gap", g, ""] for g in desk.gaps],
        *[["Disclosure", d, ""] for d in DISCLOSURE],
    ], first=True, widths=[30, 60, 90])
    rows = []
    for k in desk.kpis.values():
        for r in k.rows:
            rows.append([k.title, r.get("source"), r.get("row"), r.get("party") or r.get("label") or r.get("reference"),
                         r.get("reference"), r.get("due_date") or r.get("date"),
                         float(r["amount"]) if "amount" in r else (float(r["revenue"]) if "revenue" in r else None),
                         r.get("currency"), r.get("margin_pct") or r.get("discount_pct") or r.get("days_overdue")])
    sheet("Source Rows", ["KPI", "Source (file › sheet)", "Sheet row", "Party / item", "Reference", "Date",
                          "Amount", "Currency", "Days overdue / %"], rows, widths=[32, 48, 10, 32, 14, 12, 14, 9, 16])
    excl = [[k.title, e["source"], e["row"], e["kind"], e["reason"]] for k in desk.kpis.values() for e in k.excluded]
    sheet("Excluded Rows", ["KPI", "Source", "Sheet row", "Kind", "Reason (unknown, not zero)"], excl, widths=[32, 48, 10, 12, 90])
    if desk.forecast:
        sheet("Forecast", ["Date", f"Closing balance ({cur})", "Below buffer?", "Movements"],
              [[d.day, float(d.balance), "YES" if desk.forecast.buffer is not None and d.balance < desk.forecast.buffer else "",
                "; ".join(f"{e.label} {e.amount:+,.0f} [{e.source} row {e.row}]" for e in d.events)] for d in desk.forecast.days],
              widths=[12, 22, 14, 120])
    sheet("Assumptions & Formulas", ["KPI", "Formula", "Period", "Assumptions"],
          [[k.title, k.formula, k.period, " | ".join(k.assumptions)] for k in desk.kpis.values()], widths=[32, 80, 24, 90])
    if scenarios:
        sheet("Scenarios", ["When", "By", "Scenario (hypothetical)", "Change to lowest balance", "New lowest balance"],
              [[str(s.get("created_at", "")), s.get("name"), s["result_json"].get("label"), s["result_json"].get("low_change"),
                s["result_json"].get("test_low")] for s in scenarios], widths=[22, 18, 80, 22, 20])
    for ws in wb.worksheets:
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(desk: Desk, workspace_name: str, scenarios: list[dict] | None = None, signoff: dict | None = None,
           briefing: str | None = None) -> bytes:
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import Drawing, Line, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    cur = desk.settings["base_currency"]
    teal, copper, ink = colors.HexColor("#0F766E"), colors.HexColor("#C87D4B"), colors.HexColor("#111418")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, textColor=ink, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, textColor=teal, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=8.6, leading=11.5)
    small = ParagraphStyle("s", parent=body, fontSize=7.4, leading=9.4, textColor=colors.HexColor("#4B5563"))

    def esc(t) -> str:
        text = (str(t) if t is not None else "")
        for a, b in (("−", "-"), ("Σ ", "sum of "), ("Σ", "sum of "), ("≠", "!="), ("’", "'"), ("≥", ">="), ("≤", "<=")):
            text = text.replace(a, b)
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")

    def table(data, widths, head=True):
        t = Table([[Paragraph(esc(c), small if i else body) if not isinstance(c, Paragraph) else c for c in row]
                   for i, row in enumerate(data)], colWidths=widths, repeatRows=1 if head else 0)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#D1D5DB")),
                 ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        if head:
            style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ECFDF5"))]
        t.setStyle(TableStyle(style))
        return t

    story = [Paragraph("ClearView — Weekly Decision Desk", h1),
             Paragraph(esc(f"{workspace_name} · as of {desk.as_of:%A %d %B %Y} · currency {cur} · generated {stamp()}"), small),
             Paragraph(esc(desk.completeness.badge()), small), Spacer(1, 4)]
    if signoff:
        story.append(Paragraph(esc(f"Signed off by {signoff.get('name')} at {signoff.get('created_at')} · "
                                   f"fingerprint {str(signoff.get('payload_json', {}).get('desk_sha256', ''))[:16]}… "
                                   f"({'matches' if signoff.get('payload_json', {}).get('desk_sha256') == desk.digest() else 'DOES NOT match'} this report)"), small))
    else:
        story.append(Paragraph("<b>Not yet signed off.</b> A person must review and sign off before acting on the forecast.", small))

    story.append(Paragraph("What needs attention this week", h2))
    story += [Paragraph(esc(f"{i}. {a.text}"), body) for i, a in enumerate(desk.actions, 1)] or [Paragraph("Nothing flagged.", body)]

    story.append(Paragraph("Key figures and where they come from", h2))
    rows = [["Figure", "Value", "Formula and sources"]]
    for k in desk.kpis.values():
        val = "Unknown" if k.value is None else (f"{k.value}%" if k.unit == "%" else money(k.value, cur))
        rows.append([k.title, val, f"{k.headline}\nFormula: {k.formula}\nPeriod: {k.period}\nSources: "
                     f"{', '.join(k.sources) or '—'}; rows {', '.join(str(r['row']) for r in k.rows[:25]) or '—'}"])
    story.append(table(rows, [42 * mm, 26 * mm, 112 * mm]))

    if desk.forecast:
        f = desk.forecast
        heading = Paragraph(f"{desk.forecast.horizon}-day cash forecast ({cur}, estimate)", h2)
        d = Drawing(180 * mm, 55 * mm)
        lp = LinePlot()
        lp.x, lp.y, lp.width, lp.height = 14 * mm, 8 * mm, 160 * mm, 42 * mm
        pts = [(i, float(day.balance)) for i, day in enumerate(f.days)]
        lp.data = [pts]
        lp.lines[0].strokeColor, lp.lines[0].strokeWidth = teal, 1.6
        lo = min(min(p[1] for p in pts), float(f.buffer or 0), 0)
        hi = max(max(p[1] for p in pts), float(f.buffer or 0))
        lp.yValueAxis.valueMin, lp.yValueAxis.valueMax = lo, hi * 1.08 or 1
        lp.yValueAxis.labels.fontSize = lp.xValueAxis.labels.fontSize = 6
        lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = 0, len(pts) - 1
        lp.xValueAxis.valueSteps = list(range(0, len(pts), 5))
        lp.xValueAxis.labelTextFormat = lambda i: f.days[int(i)].day.strftime("%d %b")
        d.add(lp)
        if f.buffer is not None:
            y = lp.y + (float(f.buffer) - lo) / ((hi * 1.08 or 1) - lo) * lp.height
            d.add(Line(lp.x, y, lp.x + lp.width, y, strokeColor=copper, strokeDashArray=[3, 2], strokeWidth=0.8))
            d.add(String(lp.x + lp.width - 40, y + 2, f"buffer {money(f.buffer, cur)}", fontSize=6, fillColor=copper))
        story.append(KeepTogether([heading, d]))
        story += [Paragraph(esc("• " + a), small) for a in f.assumptions]

    if scenarios:
        story.append(Paragraph("Decisions tested (hypothetical — the workbook was not changed)", h2))
        story.append(table([["When", "By", "Scenario", "Effect on lowest balance"]] +
                           [[str(s.get("created_at", ""))[:16], s.get("name"), s["result_json"].get("label"),
                             f"{s['result_json'].get('low_change')} → {s['result_json'].get('test_low')}"] for s in scenarios[:8]],
                           [28 * mm, 26 * mm, 90 * mm, 36 * mm]))
    if briefing:
        story.append(Paragraph("Briefing (advisory)", h2))
        story += [Paragraph(esc(line), body) for line in briefing.splitlines() if line.strip() and not any(0x600 <= ord(c) <= 0x6FF for c in line)]

    story.append(Paragraph("Data limitations", h2))
    story += [Paragraph(esc("• " + g), small) for g in desk.gaps]
    excl = [[k.title, e["source"], e["row"], e["reason"]] for k in desk.kpis.values() for e in k.excluded]
    seen, uniq = set(), []
    for r in excl:
        key = (r[1], r[2], r[3])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    if uniq:
        story.append(Spacer(1, 4))
        story.append(table([["Figure", "Source", "Row", "Why it was left out"]] + uniq[:60], [38 * mm, 62 * mm, 12 * mm, 68 * mm]))
    story.append(Paragraph("Disclosure", h2))
    story += [Paragraph(esc("• " + d), small) for d in DISCLOSURE]

    buf = BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 6.5)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        canvas.drawString(15 * mm, 9 * mm, f"ClearView · {workspace_name} · {desk.as_of:%d %b %Y} · fingerprint {desk.digest()[:16]}…")
        canvas.drawRightString(195 * mm, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                      title="ClearView Weekly Decision Desk", author="ClearView").build(
        [KeepTogether(story[:4])] + story[4:], onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
