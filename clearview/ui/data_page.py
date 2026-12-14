"""Data & Mapping: upload → choose ONE sheet → confirm columns → preview excluded rows → save for verification."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .. import ingest, sandbox, services
from ..mapping import DATASETS, default_closed, suggest, validate
from ..normalize import MappingError, normalize
from ..values import CURRENCIES
from . import state
from .theme import esc, table
from .webgl import data_lattice

NONE = "— not in this sheet —"


@st.cache_data(ttl=900, max_entries=8, show_spinner=False)
def _sheets(data: bytes, name: str):
    # Parsed once per file instead of on every widget change. Errors are raised, not cached.
    return ingest.list_sheets(data, name)


@st.cache_data(ttl=900, max_entries=16, show_spinner=False)
def _table(data: bytes, name: str, sheet: str, header_row: int):
    return ingest.read_sheet(data, name, sheet, header_row)


def lattice_groups(sets: dict) -> list[dict]:
    """Normalized results → rows for the 3D data lattice (sheet row, used or left out, and why)."""
    groups = []
    for key, n in sets.items():
        if n is None:
            continue
        rows = []
        for r in n.records:
            v = r.values
            tag = " · ".join(str(v[k]) for k in ("reference", "counterparty", "category") if v.get(k))[:70]
            rows.append({"row": r.row, "ok": True, "kind": "ok", "reason": "", "label": tag})
        for e in n.excluded:
            rows.append({"row": e.row, "ok": False, "kind": e.kind, "reason": "; ".join(e.reasons)[:160], "label": ""})
        rows.sort(key=lambda r: r["row"])
        groups.append({"name": DATASETS[key].label.split(" (")[0], "source": n.source(), "rows": rows})
    return groups


def render(user: dict, ws: dict, role: str):
    st.markdown("### Data & Mapping")
    st.caption("Your file is read, never edited. Nothing reaches the Decision Desk until you confirm the sheet and the "
               "column meanings here and an Owner / CFO verifies the upload.")
    from .desk_page import load_desk
    with state.engine().begin() as conn:
        _, current, _ = load_desk(conn, ws, False)
    data_lattice(lattice_groups(current))
    st.caption("Your verified data in 3D: every cube is one sheet row. Teal rows reach the desk; copper rows could not be read "
               "and are treated as unknown, never as zero; grey rows were left out by a rule you set (closed, cancelled).")
    allowed = [k for k in DATASETS if services.can(role, "upload") or (k == "jobs" and services.can(role, "upload_jobs"))]
    pending_section(user, ws, role)
    if not allowed:
        st.info("Your role can view data but not upload it.")
        return
    st.download_button("Download the messy sample workbook (fictional) to try the mapper", sandbox.workbook(state.today()),
                       file_name=sandbox.FILENAME, on_click="ignore")
    dataset = st.radio("What are you uploading?", allowed, format_func=lambda k: DATASETS[k].label, horizontal=False)
    spec = DATASETS[dataset]
    up = st.file_uploader("Excel or CSV export (Tally, Zoho Books, QuickBooks, SAP or your own sheet)",
                          type=["xlsx", "xlsm", "xls", "csv"], key=f"file_{dataset}")
    if up is None:
        return
    data = up.getvalue()
    try:
        sheets = _sheets(data, up.name)
    except ingest.IngestError as exc:
        st.error(str(exc))
        return
    if not sheets:
        st.error("This file has no sheets to read.")
        return

    st.markdown("#### 1 · Choose the sheet")
    st.caption("Sheets are never merged. Pick the one sheet that holds this data; the others are ignored.")
    table([{"Sheet": s.name, "Rows": s.rows, "Columns": s.columns, "Header row": s.header_row,
            "Headers": ", ".join(s.headers[:8]) + ("…" if len(s.headers) > 8 else "")} for s in sheets])
    names = [s.name for s in sheets]
    default = next((i for i, s in enumerate(sheets) if sandbox.MAPPINGS.get(dataset, ("",))[0] == s.name), 0)
    sheet_name = st.selectbox("Sheet", names, index=default, key=f"sheet_{dataset}_{up.name}")
    info = sheets[names.index(sheet_name)]
    header_row = st.number_input("Header row (1 = first row)", 1, 50, info.header_row, key=f"hdr_{dataset}_{sheet_name}")
    try:
        tbl = _table(data, up.name, sheet_name, int(header_row))
    except ingest.IngestError as exc:
        st.error(str(exc))
        return
    st.dataframe(pd.DataFrame(tbl.rows[:8], index=tbl.row_numbers[:8]).astype(str).replace("None", ""), width="stretch")
    st.caption(f"Preview of the first rows (row numbers are the sheet's own). {len(tbl)} data rows found.")

    if not tbl.columns or not len(tbl):
        st.warning("This sheet has no data rows under the chosen header row. Pick another sheet or header row.")
        return
    st.markdown("#### 2 · Confirm what each column means")
    guess = suggest(dataset, tbl.columns)
    options = [NONE] + tbl.columns
    fields = {}
    cols = st.columns(2)
    for i, f in enumerate(spec.fields):
        if f.key == "currency":
            continue
        pre = guess["fields"].get(f.key)
        req = " *" if f.key in spec.required else ""
        with cols[i % 2]:
            pick = st.selectbox(f"{f.label}{req}", options, index=options.index(pre) if pre in options else 0,
                                help=f.help, key=f"m_{dataset}_{sheet_name}_{f.key}")
        if pick != NONE:
            fields[f.key] = pick
    c1, c2 = st.columns(2)
    with c1:
        mode = st.radio("Currency", ["column", "fixed"], index=0 if guess["currency"]["mode"] == "column" else 1,
                        format_func={"column": "Read it from a column", "fixed": "Every row is one currency"}.get,
                        key=f"cm_{dataset}_{sheet_name}")
        if mode == "column":
            cpre = guess["currency"]["value"] if guess["currency"]["mode"] == "column" else None
            cval = st.selectbox("Currency column", tbl.columns, index=tbl.columns.index(cpre) if cpre in tbl.columns else 0,
                                key=f"cc_{dataset}_{sheet_name}")
        else:
            fpre = guess["currency"]["value"] if guess["currency"]["mode"] == "fixed" else "AED"
            cval = st.selectbox("Currency", CURRENCIES, index=CURRENCIES.index(fpre) if fpre in CURRENCIES else 0,
                                key=f"cf_{dataset}_{sheet_name}")
    with c2:
        order = st.radio("Text dates are written", ["dmy", "mdy"], format_func={"dmy": "Day first (31/12/2026)",
                                                                                  "mdy": "Month first (12/31/2026)"}.get,
                         key=f"do_{dataset}_{sheet_name}")
        closed = st.text_input("Statuses that mean 'leave this row out'", ", ".join(default_closed(dataset)),
                               key=f"cs_{dataset}_{sheet_name}")
        blank_zero = False
        if dataset in ("receivables", "payables") and fields.get("amount_paid"):
            blank_zero = st.checkbox("Treat a blank 'amount paid' as nothing paid (recorded as an assumption)",
                                     key=f"bz_{dataset}_{sheet_name}")
    mapping = {"fields": fields, "currency": {"mode": mode, "value": cval}, "date_order": order,
               "blank_paid_is_zero": blank_zero,
               "closed_statuses": [s.strip().lower() for s in closed.split(",") if s.strip()]}

    check = validate(dataset, mapping, tbl.columns)
    for e in check.errors:
        st.error(e)
    for w in check.warnings:
        st.warning(w)
    if check.notes:
        st.markdown("**How ClearView will calculate (read before confirming)**")
        for n in check.notes:
            st.markdown(f"- {n}")
    if not check.ok:
        return

    st.markdown("#### 3 · Check the result")
    try:
        result = normalize(tbl, dataset, mapping)
    except MappingError as exc:
        st.error(str(exc))
        return
    other = sum(1 for r in result.records if r.currency != ws["base_currency"])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Rows in sheet", result.total_rows)
    m2.metric("Usable rows", len(result.records))
    m3.metric("Excluded (unknown ≠ 0)", len(result.problems))
    m4.metric(f"Not in {ws['base_currency']}", other)
    for w in result.warnings:
        st.warning(w)
    data_lattice(lattice_groups({dataset: result}), height=400)
    if result.excluded:
        with st.expander(f"Rows left out ({len(result.excluded)}) and why", expanded=bool(result.problems)):
            table([{"row": e.row, "kind": "data problem" if e.kind == "problem" else "rule", "reason": "; ".join(e.reasons),
                    "raw": ", ".join(f"{k}={v}" for k, v in list(e.raw.items())[:6])} for e in result.excluded],
                  {"row": "Sheet row", "kind": "Kind", "reason": "Why", "raw": "What the row says"})

    st.markdown("#### 4 · Confirm")
    confirm = st.checkbox(f"I confirm sheet '{sheet_name}' and the column meanings above are right for "
                          f"{spec.label.lower()}.", key=f"ok_{dataset}_{sheet_name}")
    note = st.text_input("Note for the reviewer (optional)", key=f"note_{dataset}_{sheet_name}")
    if st.button("Save upload for verification", type="primary", disabled=not confirm):
        def save():
            with state.engine().begin() as conn:
                return services.save_upload(conn, ws["id"], user, dataset, data, up.name, result, note)
        # A repeat click finds the identical pending upload (services.save_upload) and returns its number.
        bid = state.act("upload", save)
        if bid is not None:
            st.success(f"Saved as upload #{bid}. An Owner / CFO must verify it before it reaches the desk.")


def pending_section(user, ws, role):
    with state.engine().begin() as conn:
        pending = services.batches(conn, ws["id"], "pending", limit=50)
        recent = services.batches(conn, ws["id"], limit=12)
        people = {m["id"]: m["name"] for m in services.members(conn, ws["id"])}
    if pending:
        st.markdown("#### Waiting for verification")
        for b in pending:
            with st.container(border=True):
                st.markdown(f"**#{b['id']} · {DATASETS[b['dataset']].label}** — {esc(b['filename'])} › {esc(b['sheet'])}  \n"
                            f"{b['rows_used']} usable rows · {b['rows_excluded']} excluded · uploaded by "
                            f"{people.get(b['uploaded_by'], '?')} · SHA-256 `{b['sha256'][:12]}…`"
                            + (f"  \nNote: {esc(b['note'])}" if b["note"] else ""))
                with st.expander("Mapping used"):
                    st.json(b["mapping_json"])
                if services.can(role, "verify"):
                    a, r, _ = st.columns([1, 1, 3])
                    if a.button("Verify", key=f"v{b['id']}", type="primary"):
                        def verify(bid=b["id"]):
                            with state.engine().begin() as conn:
                                services.verify_batch(conn, ws["id"], user, bid)
                            return True
                        if state.act("verify", verify):
                            st.rerun()
                    if r.button("Reject", key=f"r{b['id']}"):
                        def reject(bid=b["id"]):
                            with state.engine().begin() as conn:
                                services.reject_batch(conn, ws["id"], user, bid, "Rejected by reviewer")
                            return True
                        if state.act("reject", reject):
                            st.rerun()
                else:
                    st.caption("An Owner / CFO verifies uploads (maker-checker).")
    with st.expander("Upload history"):
        table([{"id": b["id"], "dataset": b["dataset"], "file": b["filename"], "sheet": b["sheet"], "status": b["status"],
                "used": b["rows_used"], "excluded": b["rows_excluded"], "by": people.get(b["uploaded_by"], "?"),
                "at": str(b["uploaded_at"])[:16], "sha": b["sha256"][:12]} for b in recent])
