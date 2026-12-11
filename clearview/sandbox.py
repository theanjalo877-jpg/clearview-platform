"""Fictional UAE garage & passenger-transport workbook for the live sandbox.

Every company and person here is invented. Dates are relative to the day the sandbox opens, so the
'this week' view always has something to show. The workbook deliberately contains the problems real
exports have: a 'TBC' amount, a missing due date, a USD invoice, a EUR bill, a duplicated invoice number,
a job card where unit cost × quantity disagrees with the total, and an unrelated staff sheet.
"""
from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

FILENAME = "Sample_UAE_Garage_and_Transport.xlsx"
COMPANY = "Sand Falcon Auto & Transport LLC (fictional)"
OPENING_BALANCE = 68000
MIN_BUFFER = 25000

PEOPLE = [
    # email, name, role
    ("mariam@sandbox.clearview", "Mariam Haddad", "owner"),
    ("rahul@sandbox.clearview", "Rahul Menon", "accountant"),
    ("yousef@sandbox.clearview", "Yousef Khan", "operations"),
]

MAPPINGS = {
    "receivables": ("Customer Invoices", {
        "fields": {"reference": "Invoice No", "party": "Customer", "invoice_date": "Invoice Date",
                   "due_date": "Due Date", "gross_amount": "Gross Amount", "amount_paid": "Amount Received",
                   "status": "Status"},
        "currency": {"mode": "column", "value": "Currency"}}),
    "payables": ("Supplier Bills", {
        "fields": {"reference": "Bill No", "party": "Supplier", "invoice_date": "Bill Date",
                   "due_date": "Due Date", "gross_amount": "Amount", "amount_paid": "Paid", "status": "Status"},
        "currency": {"mode": "column", "value": "Currency"}}),
    "cash_plan": ("Planned Cash", {
        "fields": {"date": "Date", "description": "Description", "direction": "In / Out", "amount": "Amount"},
        "currency": {"mode": "fixed", "value": "AED"}}),
    "jobs": ("Job Cards", {
        "fields": {"reference": "Job Card", "date": "Date", "category": "Service", "quantity": "Parts Qty",
                   "unit_cost": "Unit Cost", "total_cost": "Total Cost", "revenue": "Invoice Amount",
                   "discount": "Discount", "margin_pct": "Margin %", "status": "Status"},
        "currency": {"mode": "fixed", "value": "AED"}}),
}


def mapping(dataset: str) -> tuple[str, dict]:
    from .mapping import default_closed
    sheet, m = MAPPINGS[dataset]
    full = {"date_order": "dmy", "blank_paid_is_zero": False, "closed_statuses": default_closed(dataset)}
    full.update(m)
    return sheet, full


def workbook(today: date | None = None) -> bytes:
    t = today or date.today()
    d = lambda n: t + timedelta(days=n)  # noqa: E731
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="0F766E")

    def sheet(title, headers, rows, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append(headers)
        for cell in ws[1]:
            cell.font, cell.fill = head, fill
        for row in rows:
            ws.append(row)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = max(12, max(len(str(c.value or "")) for c in col) + 2)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, date):
                    c.number_format = "dd/mm/yyyy"
        return ws

    sheet("Customer Invoices",
          ["Invoice No", "Customer", "Invoice Date", "Due Date", "Gross Amount", "Amount Received", "Currency", "Status"], [
              ["INV-2041", "Desert Line Transport", d(-42), d(-12), 11000, 0, "AED", "Open"],
              ["INV-2044", "Marina Shuttle Co.", d(-35), d(-5), 9500, 2500, "AED", "Part paid"],
              ["INV-2047", "Saffron Bay Car Rentals", d(-27), d(3), 8400, 0, "AED", "Open"],
              ["INV-2049", "Qasr Fleet Services", d(-24), d(6), 6300, 0, "AED", "Open"],
              ["INV-2050", "Palm Route Couriers", d(-16), d(14), 15750, 0, "AED", "Open"],
              ["INV-2052", "Desert Line Transport", d(-9), d(21), 12600, 0, "AED", "Open"],
              ["INV-2053", "Gulf Breeze Tours", d(-20), d(10), 4200, 0, "USD", "Open"],
              ["INV-2054", "Marina Shuttle Co.", d(-12), d(18), "TBC", 0, "AED", "Draft"],
              ["INV-2055", "Saffron Bay Car Rentals", d(-6), None, 3150, 0, "AED", "Open"],
              ["INV-2056", "Palm Route Couriers", d(-5), d(25), 5000, 0, "AED", "Open"],
              ["INV-2056", "Palm Route Couriers", d(-5), d(25), 5000, 0, "AED", "Open"],
              ["INV-2038", "Qasr Fleet Services", d(-60), d(-30), 7800, 7800, "AED", "Paid"],
              ["INV-2058", "Najd Auto Garage", d(-2), d(28), 9900, None, "AED", "Open"],
          ], first=True)
    sheet("Supplier Bills",
          ["Bill No", "Supplier", "Bill Date", "Due Date", "Amount", "Paid", "Currency", "Status"], [
              ["B-881", "Sandstone Tyre Trading", d(-33), d(-3), 4250, 0, "AED", "Open"],
              ["B-884", "Al Waha Spare Parts Trading", d(-28), d(2), 5750, 0, "AED", "Open"],
              ["B-886", "Coastline Fuel Cards", d(-25), d(5), 2500, 0, "AED", "Open"],
              ["B-889", "Harbour Lube & Filters", d(-18), d(12), 3800, 0, "AED", "Open"],
              ["B-890", "Sandstone Tyre Trading", d(-11), d(19), 6400, 0, "AED", "Open"],
              ["B-891", "Northvale Diagnostic Tools", d(-15), d(15), 1850, 0, "EUR", "Open"],
              ["B-879", "Coastline Fuel Cards", d(-50), d(-20), 2400, 2400, "AED", "Paid"],
          ])
    sheet("Planned Cash", ["Date", "Description", "In / Out", "Amount"], [
        [d(4), "Fuel card top-up", "Out", 3000],
        [d(8), "Staff salaries (WPS payroll run)", "Out", 32000],
        [d(11), "Utilities: electricity, water, telecom", "Out", 2900],
        [d(13), "Fleet insurance renewal", "Out", "n/a"],
        [d(15), "Vehicle loan instalment", "Out", 6850],
        [d(16), "Workshop rent (quarterly cheque)", "Out", 16500],
        [d(20), "School transport contract (monthly)", "In", 24000],
        [d(26), "VAT return payment", "Out", 7400],
        [d(-3), "Petty cash float (already happened)", "Out", 500],
    ])
    jobs = [
        # Job Card, Date, Service, Vehicle, Parts Qty, Unit Cost, Total Cost, Invoice Amount, Discount, Margin % (typed), Status
        ["JC-5101", d(-26), "Brake service", "Bus 14", 4, 220, 880, 1650, 0, 47, "Closed"],
        ["JC-5102", d(-25), "Tyre replacement", "Van 03", 4, 410, 1640, 2050, 180, 20, "Closed"],
        ["JC-5103", d(-23), "AC repair", "Bus 09", 1, 1350, 1350, 1600, 400, 16, "Closed"],
        ["JC-5104", d(-21), "Oil & filter", "Sedan 22", 6, 38, 228, 420, 0, 46, "Closed"],
        ["JC-5105", d(-19), "Gearbox overhaul", "Bus 02", 1, 6200, 6200, 7100, 300, 13, "Closed"],
        ["JC-5106", d(-17), "Tyre replacement", "Bus 14", 6, 455, 2730, 3300, None, 17, "Closed"],
        ["JC-5107", d(-15), "Brake service", "Van 07", 4, 215, 860, 1500, 0, 43, "Closed"],
        ["JC-5108", d(-13), "Body repair", "Sedan 18", 3, 520, 2400, 3900, 0, 38, "Closed"],
        ["JC-5109", d(-11), "AC repair", "Van 03", 2, 690, 1380, 1450, 350, 5, "Closed"],
        ["JC-5110", d(-9), "Oil & filter", "Bus 11", 8, 40, 320, 560, 0, 43, "Closed"],
        ["JC-5111", d(-7), "Battery & electrics", "Van 05", 1, 780, 780, 1150, 0, 32, "Closed"],
        ["JC-5112", d(-5), "Brake service", "Bus 09", 4, 230, 920, 1700, 0, 46, "Closed"],
        ["JC-5113", d(-3), "Tyre replacement", "Sedan 22", 4, 395, 1580, 1980, 0, 20, "Cancelled"],
        ["JC-5114", d(-2), "Gearbox overhaul", "Bus 06", 1, None, 5900, 6400, 0, 8, "Open"],
    ]
    sheet("Job Cards", ["Job Card", "Date", "Service", "Vehicle", "Parts Qty", "Unit Cost", "Total Cost",
                        "Invoice Amount", "Discount", "Margin %", "Status"], jobs)
    sheet("Staff Roster", ["Employee", "Role", "Weekly Hours", "Monthly Salary (AED)"], [
        ["R. Fernandes", "Senior technician", 48, 7800],
        ["S. Al Amiri", "Service advisor", 45, 9200],
        ["K. Bose", "Driver", 50, 4600],
        ["M. Odhiambo", "Driver", 50, 4600],
        ["H. Rahimi", "Parts clerk", 44, 5100],
    ])
    ws = wb.create_sheet("Read Me")
    ws.append(["Fictional sample workbook for the ClearView sandbox."])
    ws.append(["All companies, people and amounts are invented. Not a real business."])
    ws.append([f"Generated for the week starting {t:%d %b %Y}."])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
