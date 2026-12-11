"""Exports, briefing number-guard, backups and the loan schedule."""
import io
import json
import zipfile
from decimal import Decimal

from openpyxl import load_workbook

from clearview import backup, briefing, desk, ingest, reports, sandbox
from clearview.loans import loan_schedule
from clearview.normalize import normalize
from conftest import TODAY


def sandbox_desk():
    wb = sandbox.workbook(TODAY)
    data = {}
    for ds in ("receivables", "payables", "cash_plan", "jobs"):
        sheet, m = sandbox.mapping(ds)
        data[ds] = normalize(ingest.read_sheet(wb, sandbox.FILENAME, sheet), ds, m)
    return desk.build(data, {"min_cash_buffer": sandbox.MIN_BUFFER}, Decimal(sandbox.OPENING_BALANCE), TODAY), data


def test_pdf_excel_json():
    dk, _ = sandbox_desk()
    pdf = reports.to_pdf(dk, "Test Co", briefing=briefing.template(dk))
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000
    wb = load_workbook(io.BytesIO(reports.to_excel(dk, "Test Co")))
    assert {"Summary", "Source Rows", "Excluded Rows", "Forecast", "Assumptions & Formulas"} <= set(wb.sheetnames)
    assert any("unknown, not zero" in str(c.value) for row in wb["Excluded Rows"].iter_rows() for c in row)
    payload = json.loads(reports.to_json(dk, "Test Co"))
    assert payload["currency"] == "AED" and payload["disclosure"] and payload["desk_sha256"] == dk.digest()
    assert payload["kpis"]["overdue_receivables"]["value"] == "18000"


def test_formula_injection_escaped():
    assert reports.safe_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert reports.safe_cell("+1") == "'+1" and reports.safe_cell("@x") == "'@x"
    assert reports.safe_cell(-5) == -5 and reports.safe_cell("Normal") == "Normal"


def test_briefing_templates_and_guard():
    dk, _ = sandbox_desk()
    en, ar = briefing.template(dk, "en"), briefing.template(dk, "ar")
    assert "AED 18,000" in en and "AED 14,500" in en and "Advisory only" in en
    assert "الموجز الأسبوعي" in ar
    assert briefing.guard(en, dk.facts())[0] and briefing.guard(ar, dk.facts())[0]
    ok, stray = briefing.guard("You will save AED 42,000 next month.", dk.facts())
    assert not ok and stray == ["42,000"]
    assert not briefing.guard("الرصيد ٩٩٩٩", dk.facts())[0]  # Arabic-Indic digits are checked too


def test_ai_off_by_default(monkeypatch):
    monkeypatch.delenv("CLEARVIEW_AI", raising=False)
    dk, _ = sandbox_desk()
    text, note = briefing.ai_briefing(dk)
    assert text is None and "off" in note


def test_desk_digest_changes_with_numbers():
    dk, data = sandbox_desk()
    other = desk.build(data, {"min_cash_buffer": sandbox.MIN_BUFFER}, Decimal("1"), TODAY)
    assert dk.digest() != other.digest()


def test_encrypted_backup_round_trip_and_csv_fallback(conn, tmp_path, monkeypatch):
    from clearview import services
    wid, _ = services.create_sandbox(conn, TODAY)
    key = backup.new_key()
    monkeypatch.setenv("CLEARVIEW_BACKUP_KEY", key)
    path, note = backup.daily_backup(conn, wid, str(tmp_path))
    blob = path.read_bytes()
    assert b"Desert Line" not in blob  # encrypted at rest
    restored = backup.decrypt(blob, key.encode())
    assert restored["workspace"]["id"] == wid and restored["audit"]
    again, note2 = backup.daily_backup(conn, wid, str(tmp_path))
    assert again == path and "Last encrypted backup" in note2  # once a day
    monkeypatch.delenv("CLEARVIEW_BACKUP_KEY")
    assert backup.daily_backup(conn, wid, str(tmp_path))[0] is None
    _, data = sandbox_desk()
    z = zipfile.ZipFile(io.BytesIO(backup.csv_fallback(data)))
    assert "receivables_excluded.csv" in z.namelist()
    assert "unknown" in z.read("README.txt").decode()


def test_loan_schedule_reducing_balance():
    rows = loan_schedule(12000, 0, 12, TODAY)
    assert len(rows) == 12 and all(r[1] == 1000 for r in rows) and rows[-1][4] == 0
    rows = loan_schedule(100000, 8, 36, TODAY)
    assert rows[-1][4] == 0 and abs(sum(r[2] for r in rows) - 100000) < 0.01
    assert rows[0][3] == round(100000 * 8 / 1200, 2)
