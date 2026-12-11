import sys
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TODAY = date(2026, 12, 11)  # a Friday; all sandbox dates are relative to it


def xlsx(sheets: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = name
        for r in rows:
            ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def conn(tmp_path):
    from clearview import db
    eng = db.engine(f"sqlite:///{tmp_path / 'test.db'}")
    with eng.begin() as c:
        yield c
    db.engine.cache_clear()
