"""Advisory weekly briefing in English or Arabic.

The default briefing is a fixed template filled only with the desk's verified facts.
An optional AI rewording (Claude) can be switched on with ANTHROPIC_API_KEY + CLEARVIEW_AI=1. It receives
only those facts, and its output is discarded unless every number in it already appears in the facts.
Either way the briefing is advisory: it never changes a calculation and a person decides what to do.
"""
from __future__ import annotations

import json
import os
import re

from .desk import Desk

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
MODEL = "claude-opus-5-5"


def _n(value: str | None) -> str:
    return "—" if value is None else f"{int(float(value)):,}"


def template(desk: Desk, lang: str = "en") -> str:
    f = desk.facts()
    cur = f["currency"]
    od, rw, pw, low = f["overdue_receivables"], f["receivables_week"], f["payables_week"], f["cash_low"]
    if lang == "ar":
        lines = [f"الموجز الأسبوعي — حتى {f['as_of']}"]
        if od["value"] and od["value"] != "0":
            lines.append(f"• مبالغ متأخرة من العملاء: {cur} {_n(od['value'])} في {od['count']} فاتورة.")
        if rw["value"] and rw["value"] != "0":
            lines.append(f"• مقبوضات مستحقة هذا الأسبوع: {cur} {_n(rw['value'])}.")
        if pw["value"] and pw["value"] != "0":
            lines.append(f"• مدفوعات للموردين مستحقة هذا الأسبوع (مع المتأخرة): {cur} {_n(pw['value'])}.")
        if low["value"] is not None:
            line = f"• أدنى رصيد نقدي متوقع خلال {f['horizon_days']} يوماً: {cur} {_n(low['value'])} بتاريخ {low.get('low_date', '')}."
            if low.get("gap"):
                line += f" أقل من الحد الأدنى المحدد ({cur} {_n(low['buffer'])}) بمقدار {cur} {_n(low['gap'])}."
            lines.append(line)
        lines.append(f"• اكتمال البيانات: {f['completeness_pct']}٪ — استُبعد {f['rows_excluded']} صفاً لوجود قيم ناقصة أو غير مقروءة "
                     f"(تُعامل كغير معروفة وليست صفراً)، و{f['rows_other_currency']} صفاً بعملات أخرى دون تحويل.")
        lines.append("هذا الموجز استرشادي ومبني فقط على الأرقام المتحقق منها أعلاه. القرار للمالك، ولا يُنفَّذ أي إجراء تلقائياً.")
        return "\n".join(lines)
    lines = [f"Weekly briefing — as of {f['as_of']}"]
    if od["value"] and od["value"] != "0":
        who = ", ".join(od["parties"][:3])
        lines.append(f"• Overdue from customers: {cur} {_n(od['value'])} on {od['count']} invoice(s){' (' + who + ')' if who else ''}.")
    if rw["value"] and rw["value"] != "0":
        lines.append(f"• Customer receipts due this week: {cur} {_n(rw['value'])}.")
    if pw["value"] and pw["value"] != "0":
        lines.append(f"• Supplier payments due this week, including overdue bills: {cur} {_n(pw['value'])}.")
    if low["value"] is not None:
        line = f"• Lowest forecast cash balance in the next {f['horizon_days']} days: {cur} {_n(low['value'])} on {low.get('low_date', '')}."
        if low.get("gap"):
            line += f" That is {cur} {_n(low['gap'])} below your {cur} {_n(low['buffer'])} buffer."
        lines.append(line)
    else:
        lines.append("• No cash forecast yet: " + low["headline"])
    lines.append(f"• Data completeness {f['completeness_pct']}%: {f['rows_excluded']} rows excluded for missing or unreadable "
                 f"values (treated as unknown, not zero) and {f['rows_other_currency']} rows in other currencies, not converted.")
    lines.append("Advisory only. Built from the verified figures above; the owner decides and nothing is actioned automatically.")
    return "\n".join(lines)


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def allowed_numbers(facts) -> set[str]:
    found: set[str] = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif v is not None:
            for m in NUMBER.findall(str(v)):
                found.add(_canon(m))
    walk(facts)
    found.update({"30", "7"})  # the forecast window and the week, as stated in the facts' wording
    return found


def _canon(token: str) -> str:
    token = token.replace(",", "")
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    return token


def guard(text: str, facts: dict) -> tuple[bool, list[str]]:
    """True only if every number in the text appears in the facts."""
    allowed = allowed_numbers(facts)
    stray = [m for m in NUMBER.findall(text.translate(AR_DIGITS)) if _canon(m) not in allowed]
    return not stray, stray


def ai_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY")) and os.environ.get("CLEARVIEW_AI") == "1"


def ai_briefing(desk: Desk, lang: str = "en") -> tuple[str | None, str]:
    """Returns (text or None, note). Falls back to the template on any problem."""
    if not ai_enabled():
        return None, "AI wording is off (set ANTHROPIC_API_KEY and CLEARVIEW_AI=1 to enable)."
    facts = desk.facts()
    try:
        import anthropic

        client = anthropic.Anthropic()
        language = "Modern Standard Arabic" if lang == "ar" else "plain British English"
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=1200,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            system=("You write a short weekly cash briefing for the owner of a small UAE business. Use ONLY the facts "
                    "in the JSON. Do not calculate, estimate, round differently or introduce any number that is not "
                    "written in the facts. Mention data gaps. Say the owner decides. At most 7 bullet points."),
            messages=[{"role": "user", "content": f"Write the briefing in {language}.\n\nFACTS:\n{json.dumps(facts, ensure_ascii=False)}"}],
        )
        if response.stop_reason == "refusal":
            return None, "The AI declined; showing the standard briefing."
        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
    except Exception as exc:  # network, key, SDK — never block the desk
        return None, f"AI wording unavailable ({type(exc).__name__}); showing the standard briefing."
    ok, stray = guard(text, facts)
    if not ok:
        return None, f"AI wording discarded: it contained numbers not in the verified facts ({', '.join(stray[:5])})."
    return text, "AI-worded from verified facts only; every number was checked against the desk."
