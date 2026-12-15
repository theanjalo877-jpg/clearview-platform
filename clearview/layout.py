"""Reading the layout people actually use, before any column is interpreted.

Owners and accountants build reports by hand, so the same facts arrive in very different shapes. This module
turns the common hand-made shapes into plain tables, without changing a single cell value:

* **Side-by-side tables.** A traditional (T-account) P&L puts "Expenditure | Amount" on the left and
  "Income | Amount" on the right of the same rows. Read across, every row would pair an income name with an
  expense amount. Here each side becomes its own block; when the two sides are the expense and income halves
  of one P&L they are unfolded into one list (expenditure first, then income) under their own headings, so the
  P&L reader sees an ordinary vertical report. Any other side-by-side tables are simply separated.
* **Period in the title.** "Palm Clinic P&L A/c- NOV 2026" says the figures cover November 2026 (30 days).

Grouped rows (a department written once above its doctors), "-" for nothing, unlabelled total lines and
side columns of group subtotals are handled where each table is read (`breakdown`, `pnl`), because only there
is it known which column holds what.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import replace

from .ingest import _blank
from .sections import Section, _word, clean_header, is_total_row
from .values import parse_amount

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_name) if m})
MONTHS["sept"] = 9
MONTH_YEAR = re.compile(r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b[\s\-/'.,]*(20\d\d|\d\d)\b", re.I)


def month_period(cells) -> tuple[str, int] | None:
    """'Palm Clinic P&L A/c- NOV  2026' → ('November 2026', 30). The first month + year in the title rows wins."""
    for cell in cells:
        m = MONTH_YEAR.search(str(cell or ""))
        if not m:
            continue
        month = MONTHS[m.group(1).lower()]
        year = int(m.group(2))
        year = year + 2000 if year < 100 else year
        if 2000 <= year <= 2100:
            return f"{calendar.month_name[month]} {year}", calendar.monthrange(year, month)[1]
    return None


def _number(v) -> bool:
    if isinstance(v, bool) or _blank(v):
        return False
    if isinstance(v, (int, float)):
        return True
    amount, _, problem = parse_amount(v)
    return amount is not None or (problem or "").startswith("placeholder")


def _label(v) -> bool:
    return _word(v) if isinstance(v, str) else False


def blocks(section: Section) -> list[list[int]]:
    """Column groups of a side-by-side layout: each is a run of label columns followed by its number columns.

    A label column is one whose cells are mostly words; a number column mostly numbers. Columns that are empty
    in every row belong to no block. One block means an ordinary table.
    """
    width = len(section.columns)
    body = [r for r in section.rows if not is_total_row(r)]
    kinds = []
    for c in range(width):
        cells = [r[c] for r in body if c < len(r) and not _blank(r[c])]
        if not cells:
            kinds.append(None)
            continue
        words = sum(_label(v) for v in cells)
        nums = sum(_number(v) for v in cells)
        head = section.raw_header[c] if c < len(section.raw_header) else None
        named = isinstance(head, str) and _label(head)
        # One word cell is enough when the column has a heading of its own ("Income" over a single "SALES").
        enough = words >= 2 or (words >= 1 and named and not nums)
        kinds.append("label" if words >= 0.6 * len(cells) and enough else "num" if nums >= 0.6 * len(cells) else None)
    out: list[list[int]] = []
    cur: list[int] = []
    seen_num = False
    for c, k in enumerate(kinds):
        if k is None:
            continue
        if k == "label" and seen_num:
            out.append(cur)
            cur, seen_num = [], False
        cur.append(c)
        seen_num = seen_num or k == "num"
    if cur:
        out.append(cur)
    # A block needs both a label and a number column to be a table of its own.
    real = [b for b in out if any(kinds[c] == "label" for c in b) and any(kinds[c] == "num" for c in b)]
    return real if len(real) >= 2 else [list(range(width))]


def _side_heading(section: Section, block: list[int]) -> str:
    """The header word over a block's label column ('Expenditure', 'Income')."""
    first = block[0]
    raw = section.raw_header[first] if first < len(section.raw_header) else None
    return clean_header(raw) if not _blank(raw) else ""


def _pnl_side(heading: str) -> str | None:
    from .pnl import _heading
    return _heading(heading) if heading else None


def unfold(section: Section) -> list[Section]:
    """One section, or its side-by-side parts. Unchanged when the sheet holds one table across."""
    parts = blocks(section)
    if len(parts) < 2:
        return [section]
    sides = [(_side_heading(section, b), b) for b in parts]
    kinds = {_pnl_side(h) for h, _ in sides}
    if len(sides) == 2 and "income" in kinds and kinds & {"expense", "cost"}:
        # The two halves of one P&L: one vertical list, each half under its own heading row.
        rows, numbers = [], []
        for heading, b in sides:
            label_cols = [c for c in b if _label_col(section, c)]
            amount_col = next((c for c in b if c not in label_cols and _num_col(section, c)), None)
            if amount_col is None:
                return [section]
            rows.append((heading, None))
            numbers.append(section.header_row)
            for n, r in zip(section.row_numbers, section.rows):
                label = next((r[c] for c in label_cols if c < len(r) and not _blank(r[c])), None)
                amount = r[amount_col] if amount_col < len(r) else None
                if _blank(label) and _blank(amount):
                    continue
                rows.append((label, amount))
                numbers.append(n)
        amount_name = section.columns[sides[0][1][-1]] if section.columns else "Amount"
        unfolded = Section(section.sheet, section.header_row, ["Line", re.sub(r"\s*\(\d+\)$", "", amount_name) or "Amount"],
                           ["Line", "Amount"], section.title, rows, numbers, [], [])
        unfolded.side_by_side = [h or f"block {i + 1}" for i, (h, _) in enumerate(sides)]
        return [unfolded]
    out = []
    for heading, b in sides:
        cols = [section.columns[c] for c in b]
        rows = [tuple(r[c] if c < len(r) else None for c in b) for r in section.rows]
        keep = [(n, r) for n, r in zip(section.row_numbers, rows) if not all(_blank(v) for v in r)]
        part = replace(section, columns=cols, raw_header=[section.raw_header[c] if c < len(section.raw_header) else None for c in b],
                       title=" · ".join(x for x in (section.title, heading) if x) or None,
                       rows=[r for _, r in keep], row_numbers=[n for n, _ in keep],
                       totals=[n for n, r in keep if is_total_row(r)])
        out.append(part)
    return [p for p in out if p.rows]


def _label_col(section: Section, c: int) -> bool:
    cells = [r[c] for r in section.rows if c < len(r) and not _blank(r[c])]
    return bool(cells) and sum(_label(v) for v in cells) >= 0.6 * len(cells)


def _num_col(section: Section, c: int) -> bool:
    cells = [r[c] for r in section.rows if c < len(r) and not _blank(r[c])]
    return bool(cells) and sum(_number(v) for v in cells) >= 0.6 * len(cells)
