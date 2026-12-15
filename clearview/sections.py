"""Stacked reports: find each table on a sheet, clean its header, and never count a TOTAL row twice.

Real UAE exports (Sage, Tally, clinic and contracting workbooks) often stack several small tables on one sheet:
a specialty summary, then a cash-vs-insurance breakdown, then a monthly P&L, each with its own title, header and
"Total" / "Grand Total" line. Reading that sheet as one table would mix the headers and add each total on top of the
lines it already sums.

This module splits a sheet into *sections*:

* a section starts at a header row (mostly words, no amounts or dates) that follows a blank row or a title line,
  or at the first header on the sheet;
* the single-cell line(s) just above a header become that section's title, so titles never run into each other;
* a header that repeats the current one (page breaks in long exports) is skipped, not read as data;
* header cells are tidied (spacing, stray punctuation, common typos) only for matching and display — the cell
  values themselves are never changed.

TOTAL / Grand Total / Sub-total rows are recognised by `is_total_row` and excluded by every normaliser, so a
figure is counted once, from its detail lines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .ingest import Table, _blank
from .values import parse_amount, parse_date

TOTAL_ROW = re.compile(r"^\s*(grand\s*-?\s*totals?|sub\s*-?\s*totals?|totals?|net\s+totals?|overall\s+totals?)\b"
                       r"|\btotals?\s*:?\s*$", re.I)

# Common header typos and abbreviations in hand-made exports → the word ClearView matches on.
TYPOS = {
    "insurence": "insurance", "insurace": "insurance", "insuranse": "insurance", "ins": "insurance",
    "recievable": "receivable", "recievables": "receivables", "receivabels": "receivables",
    "payble": "payable", "paybles": "payables", "reveune": "revenue", "revenu": "revenue", "revenvue": "revenue",
    "expences": "expenses", "expence": "expense", "expensess": "expenses", "amt": "amount", "amnt": "amount",
    "ammount": "amount", "totl": "total", "toal": "total", "collcted": "collected", "colected": "collected",
    "collectd": "collected", "pendng": "pending", "pnding": "pending", "speciality": "specialty", "specialities": "specialty",
    "dept": "department", "qty": "quantity", "no": "no", "desc": "description", "descr": "description",
    "sttlement": "settlement", "setlement": "settlement", "settelment": "settlement", "pateint": "patient",
    "patiant": "patient", "cliam": "claim", "claimes": "claims", "billd": "billed", "biled": "billed",
}


def clean_header(value) -> str:
    """'  Insurence   Amt (AED) :' → 'Insurance Amount (AED)'. Display and matching only."""
    s = re.sub(r"\s+", " ", str(value).replace("\n", " ").replace(" ", " ")).strip(" :;-_*#.")
    words = []
    for w in s.split(" "):
        core = re.sub(r"[^A-Za-z]", "", w)
        fix = TYPOS.get(core.lower())
        if fix and core and fix != core.lower():
            fixed = fix.capitalize() if core[:1].isupper() else fix
            w = w.replace(core, fixed)
        words.append(w)
    return " ".join(words)


STRONG_TOTAL = re.compile(r"^\s*(grand|sub|overall)\s*-?\s*totals?\b|^\s*totals?\s*:?\s*$", re.I)


def is_total_row(values) -> bool:
    """A TOTAL / Grand Total / Sub-total line.

    "Grand Total", "Sub-total", or a bare "Total" always count. Any other label that starts or ends with "Total"
    (e.g. "Total insurance") counts only when it is the row's only text, so a customer called "Total Gas LLC"
    with an invoice number beside it is still read as a customer.
    """
    values = list(values)
    texts = [v.strip() for v in values if isinstance(v, str) and v.strip() and _word(v)]
    if not texts:
        return False
    if STRONG_TOTAL.search(texts[0]):
        return True
    return bool(TOTAL_ROW.search(texts[0])) and len(texts) == 1


def _word(v) -> bool:
    """A cell that reads as a column name: text that is not an amount, a date or a bare number."""
    if not isinstance(v, str) or not v.strip():
        return False
    s = v.strip()
    if parse_amount(s)[0] is not None:
        return False
    if parse_date(s, "dmy", allow_serial=False)[0] is not None:
        return False
    return bool(re.search(r"[A-Za-z]", s))


def _filled(row) -> list:
    return [v for v in row if not _blank(v)]


def _is_header(row) -> bool:
    cells = _filled(row)
    words = sum(1 for v in cells if _word(v))
    has_value = any(isinstance(v, (int, float, datetime, date)) and not isinstance(v, bool) for v in cells)
    return words >= 2 and not has_value and words >= 0.75 * len(cells) and not is_total_row(row)


def _is_title(row) -> bool:
    cells = _filled(row)
    return len(cells) == 1 and isinstance(cells[0], str) and bool(re.search(r"[A-Za-z]", cells[0]))


@dataclass
class Section:
    sheet: str
    header_row: int                         # 1-based row of the header in the sheet
    columns: list[str]                      # cleaned header names (unique)
    raw_header: list = field(default_factory=list)
    title: str | None = None
    rows: list[tuple] = field(default_factory=list)
    row_numbers: list[int] = field(default_factory=list)
    repeated_headers: list[int] = field(default_factory=list)
    totals: list[int] = field(default_factory=list)   # rows recognised as TOTAL lines
    side_by_side: list[str] = field(default_factory=list)   # set when two side-by-side halves were unfolded into one list

    @property
    def last_row(self) -> int:
        return self.row_numbers[-1] if self.row_numbers else self.header_row

    def table(self, filename: str) -> Table:
        t = Table(filename, self.sheet, self.header_row, list(self.columns))
        for n, row in zip(self.row_numbers, self.rows):
            t.rows.append({c: (row[i] if i < len(row) else None) for i, c in enumerate(self.columns)})
            t.row_numbers.append(n)
        return t

    @property
    def label(self) -> str:
        return self.title or ", ".join(c for c in self.columns[:3] if not c.startswith("Column "))


def _names(row) -> list[str]:
    names, seen = [], {}
    width = max((i + 1 for i, v in enumerate(row) if not _blank(v)), default=0)
    for i, v in enumerate(row[:width]):
        name = clean_header(v) if not _blank(v) else f"Column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        names.append(name)
    return names


def split(sheet: str, rows: list[tuple]) -> list[Section]:
    """Every table on the sheet, in order. Rows before the first header (report titles) become its title."""
    sections: list[Section] = []
    cur: Section | None = None
    titles: list[str] = []
    after_break = True          # start of sheet, a blank row or a title line came just before
    nonblank = [i for i, r in enumerate(rows) if not all(_blank(v) for v in r)]
    nxt = {a: b for a, b in zip(nonblank, nonblank[1:])}
    for i in nonblank:
        row, n = rows[i], i + 1
        blank_before = i == 0 or all(_blank(v) for v in rows[i - 1])
        if blank_before:
            after_break = True
        if _is_title(row):
            j = nxt.get(i)
            if cur is None or (j is not None and _is_header(rows[j])):
                titles.append(clean_header(_filled(row)[0]))
                after_break = True
                continue
            # A one-word line inside a table (a P&L heading such as "Income") stays with that table.
            cur.rows.append(row)
            cur.row_numbers.append(n)
            after_break = False
            continue
        if _is_header(row) and (cur is None or after_break):
            names = _names(row)
            if cur is not None and names == cur.columns:
                cur.repeated_headers.append(n)
                after_break = False
                continue
            cur = Section(sheet, n, names, list(row), titles[-1] if titles else None)
            sections.append(cur)
            titles = []
            after_break = False
            continue
        if cur is None:
            continue   # stray values above any header: not part of a table
        if is_total_row(row):
            cur.totals.append(n)
        cur.rows.append(row)
        cur.row_numbers.append(n)
        after_break = False
    return [s for s in sections if s.rows]


def preview(section: Section) -> str:
    """One plain-English line describing a section, for the confirmation screen."""
    span = f"rows {section.header_row}–{section.last_row}"
    cols = ", ".join(c for c in section.columns if not c.startswith("Column "))
    totals = (f"; {len(section.totals)} total line{'s' if len(section.totals) != 1 else ''} not counted"
              if section.totals else "")
    title = f"“{section.title}”" if section.title else "Untitled table"
    return f"{title} ({span}): columns {cols}{totals}."
