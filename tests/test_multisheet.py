"""Mixed-subject workbooks: sheets are listed separately and never merged."""
import pytest

from clearview import ingest
from conftest import xlsx

WB = {
    "Customer Invoices": [["Report: invoices Dec"], [], ["Invoice", "Customer", "Due Date", "Amount"], ["I1", "A", "01/12/2026", 10]],
    "Staff Roster": [["Employee", "Role", "Monthly Salary"], ["K", "Driver", 4600], ["M", "Driver", 4700]],
    "Empty": [],
}


def test_sheets_listed_separately_with_header_detection():
    data = xlsx(WB)
    sheets = {s.name: s for s in ingest.list_sheets(data, "mixed.xlsx")}
    assert set(sheets) == {"Customer Invoices", "Staff Roster", "Empty"}
    inv = sheets["Customer Invoices"]
    assert inv.header_row == 3 and inv.headers == ["Invoice", "Customer", "Due Date", "Amount"]
    assert sheets["Staff Roster"].rows == 2
    assert sheets["Empty"].rows == 0


def test_reading_one_sheet_never_pulls_columns_from_another():
    data = xlsx(WB)
    t = ingest.read_sheet(data, "mixed.xlsx", "Customer Invoices")
    assert t.columns == ["Invoice", "Customer", "Due Date", "Amount"]
    assert "Salary" not in " ".join(t.columns) and "__source_sheet" not in t.columns
    assert t.row_numbers == [4] and t.rows[0]["Customer"] == "A"
    staff = ingest.read_sheet(data, "mixed.xlsx", "Staff Roster")
    assert len(staff) == 2 and "Invoice" not in staff.columns


def test_unknown_sheet_and_bad_files_rejected():
    data = xlsx(WB)
    with pytest.raises(ingest.IngestError):
        ingest.read_sheet(data, "mixed.xlsx", "Nope")
    with pytest.raises(ingest.IngestError):
        ingest.list_sheets(b"not a zip", "x.xlsx")
    with pytest.raises(ingest.IngestError):
        ingest.list_sheets(b"a,b", "x.pdf")


def test_csv_and_duplicate_headers():
    data = "Amount,Amount,,Note\n1,2,3,x\n".encode()
    t = ingest.read_sheet(data, "x.csv", ingest.list_sheets(data, "x.csv")[0].name)
    assert len(set(t.columns)) == 4


def test_original_bytes_untouched():
    data = xlsx(WB)
    before = bytes(data)
    ingest.list_sheets(data, "mixed.xlsx")
    ingest.read_sheet(data, "mixed.xlsx", "Staff Roster")
    assert data == before
