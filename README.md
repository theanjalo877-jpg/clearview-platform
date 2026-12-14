# ClearView Business Intelligence

**A weekly cash & margin decision desk for UAE SMEs (garages, passenger transport, trading).**
ClearView reads the Excel or CSV exports a business already has. You confirm which sheet and which
columns mean what, and it answers one question: *what needs my attention this week?* Every number shows its formula and the
file, sheet and rows behind it.

> ClearView Business Intelligence is an independent portfolio project by Anjalo Theophine Wilson.
> The live sandbox uses a fictional company and invented figures. Nothing here claims real customers,
> measured savings, certification or production-grade security.

## Try it

Open the app and press **Enter Live Sandbox**. No sign-up is needed. You become *Mariam Haddad, Owner / CFO* of a fictional
Dubai garage and transport company, with its data already mapped and verified, and you land on the Weekly Decision
Desk. The sandbox is private to you and is deleted after 24 hours. Use the role pills to switch to *Rahul (Accountant / Maker)* or
*Yousef (Operations Lead)*. `?sandbox=1` on the URL does the same thing in one step.

## What it does

| Area | What you get |
|---|---|
| **Data & Mapping** | Upload xlsx/xls/csv → pick **one** sheet (sheets are never merged) → confirm each column (unit cost × quantity, currency, due date, status…) → preview exactly which rows are excluded and why → save for verification. The original file is stored unchanged with a SHA-256 fingerprint. |
| **Weekly Decision Desk** | Overdue customer receipts, receipts due this week, supplier payments due (including overdue), a 30-day day-by-day cash-buffer forecast, computed job margin and discounts. Each card has a *Show calculation & source rows* drawer. A **Data completeness** badge counts used, excluded (unknown ≠ 0), other-currency and closed rows. |
| **Test a decision** | Collect an overdue invoice, delay a receipt, reschedule a supplier bill or take a short-term loan, then compare with the baseline. The workbook and the verified data are never changed. |
| **Briefing** | An English or Arabic summary built only from the verified figures. Optional AI rewording (off by default) is discarded if it contains any number that is not in the facts. |
| **Governance** | Roles (Owner / CFO, Accountant / Maker, Operations Lead), maker-checker verification, snapshots, *Revert to last verified snapshot*, *Freeze forecast*, owner sign-off with a fingerprint of the desk, hash-chained audit log, editable thresholds. |
| **Reports** | Management PDF, Excel, JSON and an offline fallback CSV zip. Each includes the Asia/Dubai date, AED, source rows, assumptions, excluded rows and data-limitation disclosures. |
| **Guide** | Executive overview, UAE implementation guide, AED pricing calculator and the Data Governance & Fail-Safe Protocol. |

The rules that matter: an unknown value is never zero; amounts in different currencies are never added or converted; a
typed "margin %" is never used as profit; thresholds belong to the workspace, not the code.

## Run locally

```sh
python -m pip install -r requirements-dev.txt
streamlit run app.py
python -m pytest -q
```

Data is stored in `data/clearview.db` (SQLite) unless configured otherwise.

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL / Supabase connection string (`postgresql://…`). Recommended for anything beyond a demo. It can also be set in Streamlit secrets. |
| `CLEARVIEW_DB_PATH` | Path for the SQLite file when `DATABASE_URL` is not set. |
| `ANLORIS_WHATSAPP` | Number for the ANLORIS concierge dock's WhatsApp link (digits only are kept, e.g. `9715XXXXXXXX`). Empty: the link is hidden. |
| `ANLORIS_EMAIL` | Email Advisor address in the dock. Default `anjalo@anloris.ae`. |
| `ANLORIS_PORTFOLIO_URL` | `https://` link for "Explore ATW. STUDIO & ANLORIS Suite". Empty or non-https: the link is hidden. |
| `CLEARVIEW_BACKUP_KEY` | Fernet key that turns on encrypted daily workspace backups. Generate one with `python -c "from clearview.backup import new_key; print(new_key())"`. |
| `CLEARVIEW_BACKUP_DIR` | Where encrypted backups are written (default `backups/`). Point it at durable storage. |
| `ANTHROPIC_API_KEY` + `CLEARVIEW_AI=1` | Optional AI rewording of the briefing (also run `pip install anthropic`). |

## Code map

```
app.py                     Streamlit entry: landing, sandbox, session bar, navigation
masthead.html              ClearView identity (loupe animation + Three.js scene)
clearview/ingest.py        read-only sheet listing and reading, size limits
clearview/values.py        strict amount / date / currency parsing
clearview/mapping.py       dataset fields, mapping suggestions and validation
clearview/normalize.py     records + excluded rows with reasons
clearview/kpi.py           KPI objects with formula, sources, rows, assumptions
clearview/cashdesk.py      30-day forecast and scenarios
clearview/desk.py          the Weekly Decision Desk (actions, gaps, fingerprint)
clearview/db.py            SQLAlchemy tables (SQLite / PostgreSQL)
clearview/services.py      roles, maker-checker, snapshots, revert, freeze, sign-off, sandbox
clearview/audit.py         hash-chained audit log
clearview/reports.py       PDF / Excel / JSON
clearview/briefing.py      EN / AR briefing and the number guard
clearview/backup.py        encrypted backups and the CSV fallback
clearview/ui/              pages, theme, Plotly and Three.js visuals
docs/ARCHITECTURE_AUDIT.md audit of v1 and the fixes
tests/                     pytest stress suite
```

## Governance & Control Standards

- **Advisory Forecast Discipline** — Cash-buffer projections model confirmed ledger entries and scheduled due dates;
  final sign-off remains strictly human-controlled.
- **Strict Currency Isolation** — Non-AED items are isolated and flagged automatically rather than blended using
  unverified FX assumptions.
- **Tamper-Evident Audit Ledger** — Every upload verification, balance update, and sign-off is sealed in a SHA-256
  hash-chained audit trail.
- **Enterprise Data Protection** — Secured by role-based Maker-Checker controls, optional 2-step authenticator MFA,
  PostgreSQL Row-Level Security, and encrypted cloud backups.
- **Deterministic Accounting Engine** — All financial figures are computed by strict accounting rules; optional
  narrative summaries are disabled by default and number-locked to verified totals.

### Security configuration (Streamlit secrets or environment)

| Setting | Purpose |
|---|---|
| `DATABASE_URL` | Supabase PostgreSQL (otherwise a local SQLite file) |
| `CLEARVIEW_BACKUP_KEY` | Fernet key for encrypted daily backups (`python -c "from clearview.backup import new_key; print(new_key())"`) |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Backups go to the private Storage bucket `clearview-backups` (created if missing); otherwise to `CLEARVIEW_BACKUP_DIR` |
| `CLEARVIEW_MFA_KEY` | Optional Fernet key that encrypts authenticator secrets at rest (keep it stable once set) |

2-step sign-in: Governance › Account security › *Set up authenticator app* — scan the QR code (or type the setup
key), confirm a 6-digit code, save the ten single-use recovery codes. Sign-in then asks for a code after the
password. The Live Sandbox has no password and no 2-step step.

## Graphics, motion and type

- **Every page** zooms each section into place as it scrolls into view (`clearview/ui/motion.py`), over a layered
  depth backdrop; a small delivery truck rides the bottom edge with your scroll position. Respects
  `prefers-reduced-motion`; sections settle to `transform: none`, so tables, dropdowns and fullscreen work normally.
- **3D scenes** (`clearview/ui/webgl.py`, Three.js): cash sculpture (Decision Desk), data lattice of used vs
  left-out rows (Data & Mapping), scroll-pinned delivery run plus margin crown (Operations), exploded management pack
  (Reports), hash-chain helix of the audit log (Governance), assembling hero (Guide / landing). All draw real
  workspace figures; none invent numbers.
- **Type**: Inter (text), Sora (headings and figures), JetBrains Mono (hashes), IBM Plex Sans Arabic (Arabic),
  self-hosted from `static/fonts` under the SIL Open Font License (`static/fonts/OFL.txt`).

### Database startup

ClearView creates seven `cv_` tables. An existing complete legacy ClearView schema is renamed in place if its columns match and no prefixed tables exist. Use a backup before deployment. The first ready sandbox is assigned to one visitor only. Further entries create separate private workspaces. The DB badge shows the selected backend. If PostgreSQL is unavailable at startup, local SQLite changes are temporary on Streamlit Cloud and do not synchronise to PostgreSQL. Restart after restoring connectivity.

### Fail-safe behaviour

- **Database outage:** a signed-in visitor sees a plain "cannot reach its database" message (never a traceback,
  SQL or host name) and stays signed in; the next run after the database returns carries on. New visitors get a
  local sandbox meanwhile (badge `DB: Local Fallback`). PostgreSQL is retried at most once a minute, without a restart.
- **Engines** live in `st.cache_resource` with `pool_pre_ping`; stored upload rows (never edited after saving)
  are cached with `st.cache_data`. Everything runs on Streamlit's Python session channel.
- **Sessions** are tied to the signed-in user's unique email and re-checked on every run; SQLite tables use
  AUTOINCREMENT so ids are never reused. Row-level security is checked once per process, when the engine is
  created: one catalogue query, and an `ALTER TABLE … ENABLE ROW LEVEL SECURITY` only for a table missing it.
- **Double submits** (sign-off, saved tests, uploads) are recorded once.

### Speed over a remote database

- **Enter Live Sandbox** claims a sandbox built in the background beforehand: one `UPDATE` (two round trips with
  its commit), about 0.4 s even at 200 ms per round trip. The next one starts building right after, off the page
  path; if two visitors click at once, the second waits for it or builds one directly behind the spinner.
- The desk's data is three queries whatever the number of uploads.
- The footer shows `ClearView · build <commit>` (read from `.git`, or `CLEARVIEW_BUILD` if set) to confirm which
  version is live.

### Tests

`pytest` runs the unit, credibility, chaos and AppTest UI suites. To include the PostgreSQL tests (row-level
security, concurrent audit writers, dropped connections), point `CLEARVIEW_TEST_PG_URL` at a **disposable**
database: the tests drop and recreate the `cv_` tables.
