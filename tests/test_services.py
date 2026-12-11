"""Roles, maker-checker, snapshots, revert, freeze, sign-off and the audit hash chain."""
from datetime import timedelta

import pytest
from sqlalchemy import update

from clearview import audit, ingest, sandbox, services
from clearview.db import audit_log, workspaces
from clearview.normalize import normalize
from conftest import TODAY


@pytest.fixture
def sb(conn):
    wid, people = services.create_sandbox(conn, TODAY)
    return conn, wid, people


def jobs_batch(conn, wid, who):
    data = sandbox.workbook(TODAY)
    sheet, m = sandbox.mapping("jobs")
    n = normalize(ingest.read_sheet(data, sandbox.FILENAME, sheet), "jobs", m)
    return services.save_upload(conn, wid, who, "jobs", data, sandbox.FILENAME, n)


def test_sandbox_is_ready_to_use(sb):
    conn, wid, people = sb
    data, meta = services.load_data(conn, wid)
    assert all(data.values()) and all(m["status"] == "verified" for m in meta.values())
    assert services.workspace(conn, wid)["opening_balance"] == str(sandbox.OPENING_BALANCE)
    assert {p["name"] for p in people.values()} == {"Mariam Haddad", "Rahul Menon", "Yousef Khan"}


def test_role_permissions(sb):
    conn, wid, p = sb
    with pytest.raises(services.Denied):
        services.update_settings(conn, wid, p["accountant"], {"margin_floor_pct": 5})
    with pytest.raises(services.Denied):
        services.revert_to_last_verified(conn, wid, p["operations"])
    data = sandbox.workbook(TODAY)
    sheet, m = sandbox.mapping("receivables")
    n = normalize(ingest.read_sheet(data, sandbox.FILENAME, sheet), "receivables", m)
    with pytest.raises(services.Denied):  # operations may upload job cards only
        services.save_upload(conn, wid, p["operations"], "receivables", data, "x.xlsx", n)
    assert jobs_batch(conn, wid, p["operations"])


def test_maker_checker(sb):
    conn, wid, p = sb
    bid = jobs_batch(conn, wid, p["owner"])
    with pytest.raises(services.Denied):
        services.verify_batch(conn, wid, p["owner"], bid)   # cannot verify own upload when others exist
    with pytest.raises(services.Denied):
        services.verify_batch(conn, wid, p["accountant"], bid)
    bid2 = jobs_batch(conn, wid, p["accountant"])
    services.verify_batch(conn, wid, p["owner"], bid2)
    assert services.workspace(conn, wid)["active_json"]["jobs"] == bid2


def test_pending_uploads_do_not_reach_the_desk_until_verified(sb):
    conn, wid, p = sb
    before = services.workspace(conn, wid)["active_json"]["jobs"]
    bid = jobs_batch(conn, wid, p["accountant"])
    assert services.load_data(conn, wid)[1]["jobs"]["id"] == before
    assert services.load_data(conn, wid, include_pending=True)[1]["jobs"]["id"] == bid


def test_revert_to_last_verified(sb):
    conn, wid, p = sb
    services.update_settings(conn, wid, p["owner"], {"margin_floor_pct": 55})
    pending = jobs_batch(conn, wid, p["accountant"])
    services.revert_to_last_verified(conn, wid, p["owner"])
    ws = services.workspace(conn, wid)
    assert ws["settings_json"]["margin_floor_pct"] == 20
    assert services.batch(conn, wid, pending)["status"] == "rejected"


def test_freeze_and_signoff(sb):
    conn, wid, p = sb
    services.freeze_forecast(conn, wid, p["owner"], {"days": [], "low": "1"})
    assert services.workspace(conn, wid)["frozen_json"]["frozen_by"] == "Mariam Haddad"
    services.unfreeze_forecast(conn, wid, p["owner"])
    assert services.workspace(conn, wid)["frozen_json"] is None
    with pytest.raises(services.Denied):
        services.sign_off(conn, wid, p["accountant"], "abc", {})
    services.sign_off(conn, wid, p["owner"], "abc", {"x": 1})
    assert services.last_signoff(conn, wid)["payload_json"]["desk_sha256"] == "abc"


def test_audit_chain_detects_tampering(sb):
    conn, wid, _ = sb
    ok, msg = audit.verify_chain(conn, wid)
    assert ok, msg
    first = audit.entries(conn, wid)[-1]
    conn.execute(update(audit_log).where(audit_log.c.id == first["id"]).values(actor="someone-else"))
    ok, msg = audit.verify_chain(conn, wid)
    assert not ok and f"#{first['id']}" in msg


def test_expired_sandboxes_are_purged(sb):
    conn, wid, _ = sb
    conn.execute(update(workspaces).where(workspaces.c.id == wid)
                 .values(expires_at=services.now() - timedelta(hours=1)))
    assert services.purge_expired_sandboxes(conn) == 1
    assert services.workspaces_for(conn, 1) == []


def test_accounts_passwords_and_throttle(conn):
    uid = services.create_user(conn, "Owner@Example.com", "Owner", "correct horse battery")
    wid = services.create_workspace(conn, "Test Garage", uid)
    assert services.authenticate(conn, "owner@example.com", "correct horse battery")["id"] == uid
    assert services.authenticate(conn, "owner@example.com", "wrong password!!") is None
    with pytest.raises(ValueError):
        services.create_user(conn, "owner@example.com", "Dup", "another password")
    with pytest.raises(ValueError):
        services.create_user(conn, "short@example.com", "S", "short")
    for _ in range(5):
        services.authenticate(conn, "victim@example.com", "nope nope nope")
    with pytest.raises(services.Denied):
        services.authenticate(conn, "victim@example.com", "nope nope nope")
    # a sole owner may verify their own upload, and that is recorded
    data = sandbox.workbook(TODAY)
    sheet, m = sandbox.mapping("jobs")
    n = normalize(ingest.read_sheet(data, sandbox.FILENAME, sheet), "jobs", m)
    owner = services.user(conn, uid)
    services.verify_batch(conn, wid, owner, services.save_upload(conn, wid, owner, "jobs", data, "j.xlsx", n))
    assert audit.entries(conn, wid)[1]["detail_json"]["self_verified_sole_member"] is True


def test_sandbox_personas_cannot_sign_in(sb):
    conn, _, p = sb
    assert services.authenticate(conn, p["owner"]["email"], "anything at all") is None
