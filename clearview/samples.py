"""A fictional UAE medical clinic workbook shaped like a real Sage / Excel export (for the demo and the tests).

It reproduces the situation that confused a real owner: a profitable quarter (AED 930,738 income, +AED 191,890
net profit) where 80.5% of income is paid by health insurers 60–90 days later, so the bank balance dips before
the claims settle. Every figure is invented; dates are relative to `today` so the demo never goes stale.

Sheets (deliberately as an accountant exports them, not tidied for ClearView):
* "P&L Sep-Nov"      — Sage-style profit & loss: title rows, headings, nominal codes, subtotals, Period and YTD.
* "Insurance Claims" — open claims per insurer with claim and expected-settlement dates.
* "Supplier Bills"   — consumables and lab bills due.
* "Payroll & Rent"   — salaries, rent and utilities, plus expected self-pay takings.
"""
from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font

FILENAME = "AlNoor_Clinic_Sage_Q4.xlsx"
COMPANY = "Al Noor Family Clinic LLC (fictional)"
OPENING_BALANCE = 520_000
BUFFER = 475_000

INCOME = [
    ("4000", "Consultation fees - Insurance (Daman / Thiqa)", 512_430),
    ("4010", "Diagnostics & lab - Insurance claims", 236_837),
    ("4100", "Consultation fees - Self-pay (cash / card)", 132_915),
    ("4200", "Pharmacy sales (POS)", 48_556),
]
COST_OF_SALES = [("5000", "Medical consumables", 96_412), ("5010", "External laboratory fees", 41_236)]
OVERHEADS = [
    ("7000", "Doctors' & nurses' salaries", 368_400), ("7010", "Admin staff wages", 58_200), ("7100", "Clinic rent", 72_000),
    ("7200", "DEWA electricity & water", 14_880), ("7300", "Medical malpractice insurance", 9_600),
    ("7400", "Software & IT", 7_350), ("7500", "Marketing", 18_650), ("8000", "Depreciation", 15_300),
    ("7900", "Bank charges & card fees", 6_820), ("7950", "Other administrative expenses", 30_000),
]
REVENUE = sum(a for *_, a in INCOME)                       # 930,738
NET_PROFIT = REVENUE - sum(a for *_, a in COST_OF_SALES) - sum(a for *_, a in OVERHEADS)   # 191,890
INSURANCE = INCOME[0][2] + INCOME[1][2]                   # 749,267 = 80.5% of income

INSURERS = ["Daman", "Thiqa (Daman)", "NextCare", "AXA Gulf", "Neuron", "MedNet"]


def claims(today: date) -> list[tuple]:
    """Open insurance claims for the quarter, totalling exactly INSURANCE. Settlement = claim date + 90 days."""
    rows, left, n = [], INSURANCE, 36
    weights = [((i * 37) % 11) + 6 for i in range(n)]
    total_w = sum(weights)
    for i in range(n):
        amount = left if i == n - 1 else round(INSURANCE * weights[i] / total_w)
        left -= amount
        claimed = today - timedelta(days=86 - (i * 81) // (n - 1))       # 86 … 5 days ago
        rows.append((f"CLM-26-{4100 + i}", INSURERS[i % len(INSURERS)], claimed, claimed + timedelta(days=90),
                     amount, 0, "Submitted" if i % 3 else "Under review"))
    return rows


def workbook(today: date) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L Sep-Nov"
    start = today.replace(day=1) - timedelta(days=1)
    q_end = start
    q_start = (q_end.replace(day=1) - timedelta(days=40)).replace(day=1)
    ws.append([COMPANY])
    ws.append(["Profit and Loss"])
    ws.append([f"For the period {q_start:%d/%m/%Y} to {q_end:%d/%m/%Y}"])
    ws.append([])
    ws.append(["Nominal Code", "Account Name", "Period (AED)", "Year to Date (AED)"])
    for cell in ws[5]:
        cell.font = Font(bold=True)

    def block(title, lines, total_label):
        ws.append(["", title])
        for code, name, amount in lines:
            ws.append([code, name, amount, round(amount * 3.7)])
        total = sum(a for *_, a in lines)
        ws.append(["", total_label, total, round(total * 3.7)])
        return total
    income = block("INCOME", INCOME, "Total Income")
    cost = block("COST OF SALES", COST_OF_SALES, "Total Cost of Sales")
    ws.append(["", "GROSS PROFIT", income - cost, round((income - cost) * 3.7)])
    over = block("OVERHEADS", OVERHEADS, "Total Overheads")
    ws.append(["", "NET PROFIT", income - cost - over, round((income - cost - over) * 3.7)])

    c = wb.create_sheet("Insurance Claims")
    c.append(["Claim No", "Insurer", "Claim Date", "Expected Settlement", "Claim Amount (AED)", "Settled (AED)", "Status"])
    for row in claims(today):
        c.append(list(row))

    b = wb.create_sheet("Supplier Bills")
    b.append(["Supplier", "Bill No", "Bill Date", "Due Date", "Amount (AED)", "Paid (AED)", "Status"])
    for i, (name, amount, due) in enumerate([("Gulf Medical Supplies", 38_420, 6), ("Emirates Lab Partners", 21_650, 12),
                                             ("PharmaLink Distribution", 17_980, 19), ("CleanCare Services", 6_300, 26),
                                             ("Gulf Medical Supplies", 35_900, 37)]):
        b.append([name, f"BL-{7700 + i}", today - timedelta(days=30 - due), today + timedelta(days=due), amount, 0, "Open"])

    p = wb.create_sheet("Payroll & Rent")
    p.append(["Date", "Description", "Amount (AED)", "Direction"])
    month = today.replace(day=1)
    for k in range(4):
        first = (month + timedelta(days=32 * k)).replace(day=1)
        payday = first.replace(day=27)
        if payday >= today:
            p.append([payday, "Salaries & wages (WPS)", 142_200, "Out"])
        if first >= today:
            p.append([first, "Clinic rent", 24_000, "Out"])
            p.append([first + timedelta(days=9), "DEWA", 4_960, "Out"])
    for w in range(13):
        p.append([today + timedelta(days=3 + 7 * w), "Self-pay & pharmacy takings (weekly)", 13_960, "In"])
    for sheet in (c, b, p):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# A single sheet with three stacked tables, as clinic managers paste them together for the owner — messy header
# spacing and typos included, each table with its own TOTAL line. It has no invoice or due dates at all.
STACKED_FILENAME = "AlNoor_Management_Report_Q4.xlsx"
SPECIALTIES = [("General Practice", 4_120, 298_400, 41_000), ("Dental", 1_380, 214_600, 38_200),
               ("Dermatology", 960, 176_300, 22_448), ("Paediatrics", 1_105, 152_882, 21_000),
               ("Lab & Pharmacy", 2_240, 88_556, 15_000)]
CASH_INCOME = INCOME[2][2] + INCOME[3][2]                  # 181,471 collected at the counter
OTHER_OVERHEADS = sum(a for _, n, a in OVERHEADS if n not in ("Doctors' & nurses' salaries", "Admin staff wages", "Clinic rent"))


def stacked_report() -> bytes:
    """Specialty Summary + Cash vs Insurance Breakdown + Monthly P&L on one sheet (figures match `workbook`)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Management Report"
    rows: list[tuple] = [
        (COMPANY,), ("Management Report — for the period 01/09/2026 to 30/11/2026",), (),
        ("1. Specialty Summary",),
        ("  Speciality ", "Patients", "Revenu  (AED)", "Direct   Cost (AED)"),
        *[(n, p, r, c) for n, p, r, c in SPECIALTIES],
        ("Grand Total", sum(s[1] for s in SPECIALTIES), sum(s[2] for s in SPECIALTIES), sum(s[3] for s in SPECIALTIES)),
        (), (),
        ("2. Cash vs Insurance Breakdown",),
        ("Payer  Type", "Billd Amt (AED)", "Colected (AED)", "Pendng (AED) "),
        ("Insurance (Daman / Thiqa / NextCare / AXA)", INSURANCE, 0, INSURANCE),
        ("Cash / Card (self-pay & pharmacy)", CASH_INCOME, CASH_INCOME, 0),
        ("TOTAL", REVENUE, CASH_INCOME, INSURANCE),
        (),
        ("3. Monthly P&L (Sep – Nov 2026)",),
        ("Particulars  ", " Amount  (AED)"),
        ("Income",),
        ("Insurance consultations & lab claims", INSURANCE),
        ("Self-pay & pharmacy (cash / card)", CASH_INCOME),
        ("Total Income", REVENUE),
        ("Cost of Sales",),
        ("Medical consumables & external lab", sum(a for *_, a in COST_OF_SALES)),
        ("Gross Profit", REVENUE - sum(a for *_, a in COST_OF_SALES)),
        ("Operating Expenses",),
        ("Salaries & wages", OVERHEADS[0][2] + OVERHEADS[1][2]),
        ("Rent", OVERHEADS[2][2]),
        ("Utilities, insurance, IT, marketing & other", OTHER_OVERHEADS),
        ("Total Operating Expenses", sum(a for *_, a in OVERHEADS)),
        ("Net Operating Profit", NET_PROFIT),
    ]
    for r in rows:
        ws.append(list(r))
    for cell in (ws["A1"], ws["A4"], ws["A15"], ws["A21"]):
        cell.font = Font(bold=True)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
