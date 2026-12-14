"""Read-only workbook ingest.

Workbooks are opened read-only with cached values (formulas are never evaluated or
rewritten) and listed sheet by sheet. Nothing is merged across sheets: the user picks
one sheet, and its header row, for each dataset.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from zipfile import BadZipFile, ZipFile

MAX_BYTES = 15 * 1024 * 1024
MAX_EXPANDED = 60_000_000
MAX_ROWS = 100_000
MAX_COLS = 256
PREVIEW_ROWS = 8


class IngestError(ValueError):
    pass


@dataclass
class SheetInfo:
    name: str
    rows: int
    columns: int
    header_row: int            # 1-based guess
    headers: list[str]
    preview: list[list]        # first rows after the header, raw values


@dataclass
class Table:
    file: str
    sheet: str
    header_row: int
    columns: list[str]
    rows: list[dict] = field(default_factory=list)       # column -> raw value
    row_numbers: list[int] = field(default_factory=list)  # 1-based row numbers in the sheet

    def __len__(self):
        return len(self.rows)


def _kind(filename: str) -> str:
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        return "xlsx"
    if name.endswith(".xls"):
        return "xls"
    if name.endswith(".csv"):
        return "csv"
    raise IngestError("Upload an Excel workbook (.xlsx, .xlsm, .xls) or a CSV file.")


def _check_size(data: bytes, kind: str) -> None:
    if len(data) > MAX_BYTES:
        raise IngestError("Files are limited to 15 MB.")
    if kind == "xlsx":
        try:
            with ZipFile(io.BytesIO(data)) as archive:
                if sum(i.file_size for i in archive.infolist()) > MAX_EXPANDED:
                    raise IngestError("This workbook expands beyond 60 MB. Export the sheets you need instead.")
        except BadZipFile as exc:
            raise IngestError("This is not a readable Excel workbook. Save an unprotected .xlsx copy and try again.") from exc


def _raw_sheets(data: bytes, filename: str):
    """Yield (sheet name, iterator of row tuples). Values are raw cell values."""
    kind = _kind(filename)
    _check_size(data, kind)
    if kind == "csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            # Guessing the code page would silently garble names and currency symbols.
            raise IngestError("This CSV is not saved as UTF-8. In Excel use Save As › 'CSV UTF-8', "
                              "or upload the .xlsx instead.") from exc
        yield "CSV", (tuple(r) for r in csv.reader(io.StringIO(text)))
        return
    if kind == "xls":
        import xlrd
        try:
            book = xlrd.open_workbook(file_contents=data, on_demand=True)
        except Exception as exc:  # xlrd raises several unrelated types
            raise IngestError("This .xls file could not be read. Save it as .xlsx and try again.") from exc
        try:
            for sheet in book.sheets():
                def rows(sheet=sheet):
                    for r in range(sheet.nrows):
                        out = []
                        for c in range(sheet.ncols):
                            cell = sheet.cell(r, c)
                            if cell.ctype == xlrd.XL_CELL_DATE:
                                out.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                            elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                                out.append(None)
                            else:
                                out.append(cell.value)
                        yield tuple(out)
                yield sheet.name, rows()
        finally:
            book.release_resources()
        return
    from openpyxl import load_workbook
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except Exception as exc:
        raise IngestError("This workbook could not be opened. Save an unprotected .xlsx copy and try again.") from exc
    try:
        for sheet in book.worksheets:
            if (sheet.max_column or 0) > MAX_COLS:
                raise IngestError(f"Sheet '{sheet.title}' has more than {MAX_COLS} columns.")
            yield sheet.title, sheet.values
    finally:
        book.close()


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _guess_header(rows: list[tuple]) -> int:
    """Index (0-based) of the first row that looks like column names."""
    best, best_score = 0, -1
    for i, row in enumerate(rows[:15]):
        texts = sum(1 for v in row if isinstance(v, str) and v.strip() and not v.strip().replace(".", "").isdigit())
        filled = sum(not _blank(v) for v in row)
        if texts >= 2 and texts >= filled * 0.6 and texts > best_score:
            best, best_score = i, texts
            if texts >= 3:
                break
    return best


def header_names(row: tuple) -> list[str]:
    names, seen = [], {}
    for i, value in enumerate(row):
        name = str(value).strip() if not _blank(value) else f"Column {i + 1}"
        if isinstance(value, (datetime, date)):
            name = f"Column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        names.append(name)
    return names


UNREADABLE = "This file could not be read completely (it may be damaged or truncated). Save a fresh copy and try again."


def _guarded(fn):
    """Any reader failure becomes an IngestError with a plain message: never a traceback in the page."""
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except IngestError:
            raise
        except MemoryError as exc:
            raise IngestError("This file is too large to read here. Export only the sheet you need.") from exc
        except Exception as exc:  # csv.Error, zip/XML parse errors, xlrd errors, ...
            raise IngestError(UNREADABLE) from exc
    wrapper.__name__, wrapper.__doc__ = fn.__name__, fn.__doc__
    return wrapper


@_guarded
def list_sheets(data: bytes, filename: str) -> list[SheetInfo]:
    infos = []
    for name, rows in _raw_sheets(data, filename):
        head, count, filled, width = [], 0, 0, 0
        for row in rows:
            count += 1
            if count > MAX_ROWS:
                raise IngestError(f"Sheet '{name}' has more than {MAX_ROWS:,} rows.")
            if not all(_blank(v) for v in row):
                filled += 1
                width = max(width, max(i + 1 for i, v in enumerate(row) if not _blank(v)))
            if len(head) < 15 + PREVIEW_ROWS:
                head.append(row)
        h = _guess_header(head) if head else 0
        headers = header_names(head[h][:width]) if head else []
        preview = [list(r[:width]) for r in head[h + 1:h + 1 + PREVIEW_ROWS] if not all(_blank(v) for v in r)]
        infos.append(SheetInfo(name, max(0, filled - 1), width, h + 1, headers, preview))
    return infos


@_guarded
def read_sheet(data: bytes, filename: str, sheet: str, header_row: int | None = None) -> Table:
    for name, rows in _raw_sheets(data, filename):
        if name != sheet:
            continue
        all_rows = []
        for i, row in enumerate(rows, 1):
            if i > MAX_ROWS:
                raise IngestError(f"Sheet '{name}' has more than {MAX_ROWS:,} rows.")
            all_rows.append(row)
        if not all_rows:
            return Table(filename, sheet, 1, [])
        h = (header_row - 1) if header_row else _guess_header(all_rows)
        if h >= len(all_rows):
            raise IngestError("The header row is beyond the end of the sheet.")
        columns = header_names(all_rows[h])
        table = Table(filename, sheet, h + 1, columns)
        for offset, row in enumerate(all_rows[h + 1:], start=h + 2):
            if all(_blank(v) for v in row):
                continue
            table.rows.append({col: (row[i] if i < len(row) else None) for i, col in enumerate(columns)})
            table.row_numbers.append(offset)
        return table
    raise IngestError(f"Sheet '{sheet}' was not found in {filename}.")


@_guarded
def read_all(data: bytes, filename: str) -> list[tuple[str, list[tuple]]]:
    """Every sheet's raw rows (for finding several tables stacked on one sheet)."""
    out = []
    for name, rows in _raw_sheets(data, filename):
        got = []
        for i, row in enumerate(rows, 1):
            if i > MAX_ROWS:
                raise IngestError(f"Sheet '{name}' has more than {MAX_ROWS:,} rows.")
            got.append(tuple(row))
        out.append((name, got))
    return out
