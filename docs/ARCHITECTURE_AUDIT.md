# ClearView architecture audit

Audit of `theanjalo877-jpg/clearview-platform` at commit `0973253`, carried out 11 December 2026 before the v2 rebuild. Every loophole below was reproduced against the code with a small probe script, not inferred from reading alone.

## Summary

The Finance workspace (`finance.py`, `finance_workspace.py`) is careful in several places. It excludes rows with an unreadable amount, never sums across currencies within one view, lists skipped rows with their sheet and row number, flags shared references, and leaves the workbook unchanged in its cash scenarios. The Business operations workspace (`operations.py`) is where the five analytical loopholes live. Neither workspace has users, roles, persistence or an audit trail: everything is held in one browser session and lost on refresh.

## The five analytical loopholes

| # | Loophole | Where | Reproduced behaviour | Why it matters | Fix in v2 |
|---|---|---|---|---|---|
| 1 | **Column ambiguity** | `operations.py` `SEMANTIC_ALIASES`: `"cost"` includes `unit_cost`; `"profit"` includes `margin` | A job sheet with Revenue 1,000 × 2 rows, Unit Cost 100, Quantity 8 is read as cost 200 and margin 90%. The true margin is 20% (cost 1,600), so the "costs are using up most of your sales" prompt never fires. A `Margin` column holding 22.5 (a percentage) is summed as a profit amount. | Management sees a healthy business where the opposite is true. | Unit cost and total cost are separate fields. Total cost = Unit cost × Quantity is computed only when Quantity is mapped; otherwise the margin KPI is unavailable with a reason. A margin % column is informational only and never treated as an amount. Every mapping is previewed and confirmed by a person before any KPI is computed. |
| 2 | **Blind multi-sheet concatenation** | `operations.py` `read_file` | A workbook with "Job cards" (Job, Revenue) and "Staff" (Employee, Salary) becomes one table with columns `Job, Revenue, __source_sheet, Employee, Salary`, half of every row empty. | Totals and charts mix unrelated subjects. | Workbooks are opened read-only and listed sheet by sheet with row counts and a preview. The user selects one sheet per dataset. Nothing is merged. |
| 3 | **Hard-coded thresholds** | `operations.py` `analyse_business_table`: discount `>= .05`, margin `< 25`, open orders `> .15`, team hours `> 1.6×` | A 6% discount triggers "Discounts are taking a bite out of sales" for every business, including ones where 8% is policy. | Alerts ignore industry and company context. | Thresholds are stored per workspace and edited by the Owner/CFO or Accountant, and each one is quoted next to its alert. Alerts are worded as prompts to review, not conclusions. |
| 4 | **Silent NaN-to-zero** | `operations.py` `make_visual_suite` (`.fillna(0)` on revenue, cost, profit, discount); `analyse_business_table` (discount `.fillna(0)`) | Revenue values `"n/a"` and blank are charted as 0, while their costs are still counted. | Understates revenue and overstates cost pressure, with no visible sign. | Unknown values are never zero. A row missing a value a KPI needs is excluded from that KPI and listed with its reason. Every view shows a **Data completeness & excluded rows** badge. |
| 5 | **Missing row-level traceability** | `operations.py` decision cards, charts | Findings say "Discounts equal 6.0% of the sales amount in this file" with no sheet, row numbers, period, currency or formula. | Nobody can check a figure against the books. | Every KPI card has a **Show calculation & source rows** drawer: formula, filters, file, sheet, row numbers, currency, date range, included and excluded rows. Exports carry the same references. |

## Hard-coded demo values and assumptions

| Location | Value | Effect | v2 handling |
|---|---|---|---|
| `finance_workspace.py` `demo()` | Four invented invoices and bills dated relative to today | Fine as a sample, but there is no way to tell it apart from real data once charts render | Replaced by a labelled, fictional UAE garage and transport sandbox in its own workspace |
| `finance_workspace.py` forecast | Opening balance defaults to AED 10,000 for the sample | A made-up balance drives the funding gap | The opening balance must be entered and is stored as a dated, attributed assumption; no default |
| `finance_workspace.py` | Receipt delay 14 days, loan rate 8%, term 36, forecast 90 days | Defaults look like recommendations | Kept as editable inputs, recorded with each saved scenario |
| `finance.py` `BRANDS` | `ANT` → Antarria, `TDH` → The Design House | Sheet-name prefixes silently assign rows to two specific businesses | Removed; company comes from a mapped column or the workspace |
| `finance.py` `money()` | Strips AED/USD/EUR/GBP/$/€/£ prefixes but does not record the currency it removed | A "USD 500" cell in an AED column is counted as AED 500 | Currency is detected per cell and per column; a mismatch excludes the row with a reason |
| `operations.py` `SAMPLE_OPERATIONS` | Seven fictional orders | Sample only | Replaced by the sandbox job-card sheet |
| `operations.py` status rule | Anything not matching `complete|paid|delivered` counts as open | "Closed", "Invoiced", "Done" count as open | Status values are mapped explicitly to open or closed during confirmation |
| `finance.py` `day_of()` | Accepts `%Y-%m-%d`, `%d/%m/%Y`, `%d-%m-%Y` only | Other formats become "missing date" (handled correctly as exclusions) | Same strict parsing plus Excel serial dates; ambiguous text dates are excluded, not guessed |

## Platform gaps

| Gap | Effect | v2 handling |
|---|---|---|
| No users or roles | Anyone with the link sees and changes everything | Sign-in with Owner/CFO, Accountant/Maker and Operations Lead roles, enforced in server-side Python, not the browser |
| Session-only data | Uploads, assumptions and scenarios vanish on refresh | Durable `workspaces`, `upload_batches`, `scenario_runs` and `audit_log` tables (SQLite locally, PostgreSQL/Supabase via `DATABASE_URL`) |
| No history | No record of who uploaded, mapped or decided what | Append-only, SHA-256 hash-chained audit log |
| No verification step | Any upload becomes "the numbers" immediately | Snapshots are marked verified by the Owner/CFO, who cannot verify a batch they uploaded; revert to the last verified snapshot; freeze the forecast |
| CSV-only exports | No management report | Management PDF plus Excel and JSON exports with dates, AED, source references and limitations |
| Devcontainer flags | `--server.enableCORS false --server.enableXsrfProtection false`, Python 3.11, unpinned Streamlit | Flags removed, Python 3.12, pinned requirements |
| README privacy claim | "Not stored by the application" was not a full lifecycle statement | Replaced with an accurate description of what is stored, where, and for how long |

## What is kept

- The Finance parsing rules for amounts, statuses and shared references, re-implemented strictly in `clearview/values.py` and `clearview/normalize.py`, and the reducing-balance loan schedule (now `clearview/loans.py`, used by the "take a short-term loan" scenario). All are covered by the new tests.
- The old `finance.py`, `finance_workspace.py`, `operations.py` and `upload_guide.py` were removed. Their history is in git. The Operations page now works on a confirmed, verified job-card sheet.
- The masthead identity (`masthead.html`), including the loupe animation and Three.js scene.
- The principle that scenarios never edit the uploaded workbook.

## Where each fix lives (v2)

| Loophole | Fix | Code | Tests |
|---|---|---|---|
| 1. `unit_cost` as a total; margin % as profit | Exact-alias mapping suggestions, `unit_cost` requires `quantity`, unit × qty cross-checked against total (0.5%), margin recomputed and typed margin shown only for comparison | `mapping.py`, `normalize.py`, `kpi.job_margin` | `tests/test_unit_cost.py` |
| 2. Blind multi-sheet concatenation | One sheet chosen explicitly per dataset; sheets never merged | `ingest.py`, Data & Mapping page | `tests/test_multisheet.py` |
| 3. Hard-coded 5% / 25% alerts | Workspace thresholds (margin floor, discount ceiling, buffer, week, horizon) changed only by the Owner / CFO and recorded in the audit log | `kpi.DEFAULT_SETTINGS`, `services.update_settings` | `tests/test_unit_cost.py::test_thresholds_come_from_settings_not_constants` |
| 4. Silent NaN-to-zero | Unknown values excluded with a reason; completeness badge; blank-paid-as-zero only as an explicit, recorded choice | `values.py`, `normalize.py`, `kpi.completeness` | `tests/test_nan_exclusion.py` |
| 5. No traceability | Each record keeps its sheet row number; each KPI carries formula, sources, rows, excluded rows, period and assumptions; uploads keep SHA-256 and mapping | `kpi.KPI`, `desk.py`, `reports.py` | `tests/test_reports.py`, `tests/test_cash_buffer.py` |

## Residual risks after v2

- No multi-factor authentication or single sign-on yet.
- Streamlit Community Cloud storage is temporary; the sandbox resets when the app restarts. Production needs `DATABASE_URL` pointing at managed PostgreSQL with backups.
- The audit chain is tamper-evident, not tamper-proof: a database superuser can rewrite it, but verification and earlier exports reveal the change.
- No currency conversion: non-AED rows are excluded from AED totals and counted, never converted with an invented rate.
- The forecast is an estimate from entered opening cash and recorded dates. It cannot know when a customer will actually pay or about unrecorded expenses.
- Not yet validated with real garage or transport operators, and no independent security test.
