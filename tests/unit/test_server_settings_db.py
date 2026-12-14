# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Server-wide settings stored in the database (``server_settings``).

The global cache cap and the cap a new org starts with used to come only from
env vars, and ``PATCH /v1/admin/settings`` changed them in memory until the
next restart.  Now a value an admin stores wins over the env var, which wins
over the built-in default; the value survives a restart; every change writes
one audit entry in the same transaction; and a mirror (or a server without a
database) keeps the old in-memory behaviour.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import sqlite3
from types import SimpleNamespace

import pytest

fastapi = pytest.importorskip("fastapi", reason="server extras not installed")
aiosqlite = pytest.importorskip("aiosqlite", reason="aiosqlite required for DB tests")

from fastapi.testclient import TestClient

from cvcpkg.server import app as app_module
from cvcpkg.server.app import create_app
from cvcpkg.server.models import TokenRole

GIB = 1024**3
GLOBAL = "global_cache_storage_limit_bytes"
ORG = "org_storage_limit_bytes"


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    """A sqlite-backed server that a test can start (and restart) on one database.

    The env layer is pinned to the built-in defaults, whatever the process
    environment says; a test that wants an env value patches the module global
    and its source the way the import-time env parsing would have set them.
    """
    db_path = tmp_path / "settings.db"
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("CVCPKG_DATABASE_URL", db_url)
    monkeypatch.delenv("CVCPKG_MIRROR_MODE", raising=False)
    monkeypatch.setattr(app_module, "MIRROR_MODE", False)
    monkeypatch.setattr(app_module, "GLOBAL_CACHE_STORAGE_LIMIT_BYTES", 100 * GIB)
    monkeypatch.setattr(app_module, "ORG_STORAGE_LIMIT_BYTES", 10 * GIB)
    monkeypatch.setattr(app_module, "_SERVER_SETTING_SOURCES", {GLOBAL: "default", ORG: "default"})

    from cvcpkg.server.db import create_tables, dispose_engine, init_db
    from cvcpkg.server.db_stores import DbTokenStore

    async def _seed():
        init_db(db_url)
        await create_tables()
        store = DbTokenStore(tmp_path)
        admin = await store.create("set-admin", TokenRole.admin)
        pub = await store.create("set-pub", TokenRole.publisher)
        await dispose_engine()
        return admin, pub

    admin, pub = asyncio.run(_seed())

    def start(**kw) -> TestClient:
        return TestClient(create_app(state_dir=tmp_path), **kw)

    return SimpleNamespace(start=start, admin=admin, pub=pub, db=db_path)


def _h(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def _settings(client, admin) -> dict:
    r = client.get("/v1/admin/settings", headers=_h(admin))
    assert r.status_code == 200, r.text
    return r.json()


def _patch(client, admin, body):
    return client.patch("/v1/admin/settings", json=body, headers=_h(admin))


def _publish(client, tok, *, name="zlib", version="1.0.0", content=b"x" * 100, org=""):
    params = {"name": name, "version": version, "platform": "linux", "arch": "x86_64"}
    if org:
        params["org"] = org
    return client.post(
        "/v1/publish",
        params=params,
        files={"file": (f"{name}-{version}.tar.zst", io.BytesIO(content))},
        headers=_h(tok),
    )


def _chunked_publish(client, tok, *, name, version, content):
    params = {"name": name, "version": version, "platform": "linux", "arch": "x86_64"}
    r = client.post("/v1/upload/init", params=params, headers=_h(tok))
    assert r.status_code == 201, r.text
    upload_id = r.json()["upload_id"]
    r = client.patch(
        f"/v1/upload/{upload_id}",
        content=content,
        headers={**_h(tok), "Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 200, r.text
    return client.post(
        f"/v1/upload/{upload_id}/complete",
        params={"expected_sha256": hashlib.sha256(content).hexdigest()},
        headers=_h(tok),
    )


def _stored_rows(db_path) -> dict:
    con = sqlite3.connect(db_path)
    try:
        return {
            k: (v, by)
            for k, v, by in con.execute("SELECT key, value, updated_by FROM server_settings")
        }
    finally:
        con.close()


# ── Precedence: db > env > default ──────────────────────────────


class TestPrecedence:
    def test_default_then_env_then_db_then_back(self, srv, monkeypatch):
        with srv.start() as c:
            s = _settings(c, srv.admin)
            assert s["persistent"] is True
            assert s[GLOBAL] == 100 * GIB
            assert s["settings"][GLOBAL] == {
                "value": 100 * GIB,
                "source": "default",
                "env_var": "CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES",
            }
            assert s["settings"][ORG]["source"] == "default"

            # The env var, as import-time parsing would have applied it.
            monkeypatch.setattr(app_module, "GLOBAL_CACHE_STORAGE_LIMIT_BYTES", 250 * GIB)
            app_module._SERVER_SETTING_SOURCES[GLOBAL] = "env"
            s = _settings(c, srv.admin)
            assert s[GLOBAL] == 250 * GIB
            assert s["settings"][GLOBAL]["source"] == "env"

            # A stored value wins over the env var.
            r = _patch(c, srv.admin, {GLOBAL: "300GiB"})
            assert r.status_code == 200, r.text
            assert r.json() == {
                "message": "settings updated",
                "updated": {GLOBAL: 300 * GIB},
                "persisted": True,
            }
            s = _settings(c, srv.admin)
            entry = s["settings"][GLOBAL]
            assert s[GLOBAL] == 300 * GIB
            assert entry["source"] == "db"
            assert entry["updated_by"] == "set-admin"
            assert entry["updated_at"]
            assert entry["fallback"] == {"value": 250 * GIB, "source": "env"}
            # Only the stored setting changed; the other still falls through.
            assert s["settings"][ORG]["source"] == "default"
            # A persistent PATCH leaves the env layer alone.
            assert app_module.GLOBAL_CACHE_STORAGE_LIMIT_BYTES == 250 * GIB

            # null drops the stored value: the env var applies again.
            r = _patch(c, srv.admin, {GLOBAL: None})
            assert r.status_code == 200, r.text
            assert r.json()["updated"] == {GLOBAL: None}
            s = _settings(c, srv.admin)
            assert s[GLOBAL] == 250 * GIB
            assert s["settings"][GLOBAL]["source"] == "env"
        assert _stored_rows(srv.db) == {}

    def test_env_source_detection(self, monkeypatch):
        var = "CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES"
        monkeypatch.setenv(var, "250GiB")
        assert app_module._env_setting_source(var) == "env"
        monkeypatch.setenv(var, "1024")
        assert app_module._env_setting_source(var) == "env"
        # Empty (the compose passthrough's ${VAR:-}) or mistyped: the default is
        # what the server uses, so that is what it reports.
        monkeypatch.setenv(var, "")
        assert app_module._env_setting_source(var) == "default"
        monkeypatch.setenv(var, "lots")
        assert app_module._env_setting_source(var) == "default"
        monkeypatch.delenv(var)
        assert app_module._env_setting_source(var) == "default"

    def test_stored_global_cap_is_enforced_on_both_publish_paths(self, srv):
        with srv.start() as c:
            assert _patch(c, srv.admin, {GLOBAL: 50}).status_code == 200
            r = _publish(c, srv.pub, content=b"x" * 100)
            assert r.status_code == 413, r.text
            assert "global cache storage limit" in r.text
            r = _chunked_publish(c, srv.pub, name="big", version="1.0.0", content=b"y" * 100)
            assert r.status_code == 413, r.text
            assert "global cache storage limit" in r.text

            # Dropping it puts the 100 GiB default back.
            assert _patch(c, srv.admin, {GLOBAL: None}).status_code == 200
            assert _publish(c, srv.pub, content=b"x" * 100).status_code == 200
            r = _chunked_publish(c, srv.pub, name="big", version="1.0.0", content=b"y" * 100)
            assert r.status_code == 200, r.text

    def test_zero_global_cap_means_unlimited(self, srv, monkeypatch):
        monkeypatch.setattr(app_module, "GLOBAL_CACHE_STORAGE_LIMIT_BYTES", 10)
        with srv.start() as c:
            assert _publish(c, srv.pub, content=b"x" * 100).status_code == 413
            assert _patch(c, srv.admin, {GLOBAL: 0}).status_code == 200
            assert _publish(c, srv.pub, content=b"x" * 100).status_code == 200

    def test_new_org_starts_with_the_stored_default(self, srv):
        with srv.start() as c:
            r = c.post(
                "/v1/orgs", json={"slug": "before", "display_name": "B"}, headers=_h(srv.pub)
            )
            assert r.status_code in (200, 201), r.text
            assert r.json()["storage_limit_bytes"] == 10 * GIB

            assert _patch(c, srv.admin, {ORG: "20GiB"}).status_code == 200
            r = c.post("/v1/orgs", json={"slug": "after", "display_name": "A"}, headers=_h(srv.pub))
            assert r.status_code in (200, 201), r.text
            assert r.json()["storage_limit_bytes"] == 20 * GIB
            # An existing org keeps its own cap.
            org = c.get("/v1/orgs/before", headers=_h(srv.admin)).json()["org"]
            assert org["storage_limit_bytes"] == 10 * GIB


# ── Persistence across a restart ────────────────────────────────


class TestPersistence:
    def test_stored_settings_survive_a_restart(self, srv, monkeypatch):
        with srv.start() as c:
            r = _patch(c, srv.admin, {GLOBAL: "300GiB", ORG: 20 * GIB})
            assert r.status_code == 200, r.text
        # Shut down: the lifespan disposed the engine.  The rows are on disk.
        assert _stored_rows(srv.db) == {
            GLOBAL: (300 * GIB, "set-admin"),
            ORG: (20 * GIB, "set-admin"),
        }

        # A restart reads the env layer afresh (a deploy's env file) and must
        # still find the stored values in force.
        monkeypatch.setattr(app_module, "GLOBAL_CACHE_STORAGE_LIMIT_BYTES", 250 * GIB)
        monkeypatch.setattr(app_module, "_SERVER_SETTING_SOURCES", {GLOBAL: "env", ORG: "default"})
        with srv.start() as c:
            s = _settings(c, srv.admin)
            assert s[GLOBAL] == 300 * GIB
            assert s[ORG] == 20 * GIB
            assert s["settings"][GLOBAL]["source"] == "db"
            assert s["settings"][GLOBAL]["fallback"] == {"value": 250 * GIB, "source": "env"}
            assert s["settings"][ORG]["source"] == "db"
            r = c.post("/v1/orgs", json={"slug": "later", "display_name": "L"}, headers=_h(srv.pub))
            assert r.json()["storage_limit_bytes"] == 20 * GIB

    def test_nothing_is_seeded(self, srv, monkeypatch):
        """Starting a server stores nothing: prod keeps its env value until an admin PATCHes."""
        monkeypatch.setattr(app_module, "GLOBAL_CACHE_STORAGE_LIMIT_BYTES", 250 * GIB)
        monkeypatch.setattr(app_module, "_SERVER_SETTING_SOURCES", {GLOBAL: "env", ORG: "default"})
        with srv.start() as c:
            s = _settings(c, srv.admin)
            assert s[GLOBAL] == 250 * GIB
            assert s["settings"][GLOBAL]["source"] == "env"
        assert _stored_rows(srv.db) == {}


# ── Audit ───────────────────────────────────────────────────────


class TestAudit:
    def _entries(self, c, admin) -> list[dict]:
        r = c.get("/v1/audit", params={"action": "admin_settings_update"}, headers=_h(admin))
        assert r.status_code == 200, r.text
        return r.json()["entries"]

    def test_each_change_writes_one_entry(self, srv):
        with srv.start() as c:
            assert _patch(c, srv.admin, {GLOBAL: "300GiB", ORG: 20 * GIB}).status_code == 200
            assert _patch(c, srv.admin, {GLOBAL: None}).status_code == 200
            entries = self._entries(c, srv.admin)
            assert len(entries) == 2
            by_detail = sorted(e["detail"] for e in entries)
            assert all(e["actor"] == "set-admin" for e in entries)
            assert all(e["target"] == "settings" for e in entries)
            assert all(d.endswith("stored=db") for d in by_detail)
            assert any(str(300 * GIB) in d and str(20 * GIB) in d for d in by_detail)
            assert any(f"'{GLOBAL}': None" in d for d in by_detail)
            assert c.get("/v1/audit/verify", headers=_h(srv.admin)).json()["ok"] is True

    def test_rejected_change_stores_and_logs_nothing(self, srv):
        with srv.start() as c:
            # The second value is bad: nothing is written, not even the first.
            r = _patch(c, srv.admin, {GLOBAL: 5, ORG: -1})
            assert r.status_code == 422
            assert self._entries(c, srv.admin) == []
        assert _stored_rows(srv.db) == {}

    def test_failed_audit_rolls_the_change_back(self, srv, monkeypatch):
        """The stored value and its audit entry commit together or not at all."""

        async def boom(*a, **kw):
            raise RuntimeError("audit store down")

        with srv.start(raise_server_exceptions=False) as c:
            with monkeypatch.context() as m:
                m.setattr(app_module._db_audit, "record", boom)
                assert _patch(c, srv.admin, {GLOBAL: 5}).status_code == 500
            assert _settings(c, srv.admin)["settings"][GLOBAL]["source"] == "default"
        assert _stored_rows(srv.db) == {}


# ── Validation and access ───────────────────────────────────────


class TestValidation:
    @pytest.mark.parametrize(
        "body",
        [
            {GLOBAL: -1},
            {GLOBAL: True},
            {GLOBAL: "lots"},
            {GLOBAL: 1.5},
            {GLOBAL: [1]},
            {GLOBAL: 2**63},
            {"max_upload_bytes": 1},
            {GLOBAL: 1, "typo_limit_bytes": 2},
            {},
            [1, 2],
        ],
    )
    def test_bad_bodies_are_422(self, srv, body):
        with srv.start() as c:
            r = c.patch("/v1/admin/settings", json=body, headers=_h(srv.admin))
            assert r.status_code == 422, (body, r.text)
        assert _stored_rows(srv.db) == {}

    def test_sizes_and_counts_are_accepted(self, srv):
        with srv.start() as c:
            for raw, want in (("1GiB", GIB), ("512", 512), (2048, 2048), (4096.0, 4096)):
                r = _patch(c, srv.admin, {ORG: raw})
                assert r.status_code == 200, r.text
                assert r.json()["updated"] == {ORG: want}

    def test_admin_only(self, srv):
        with srv.start() as c:
            assert c.get("/v1/admin/settings").status_code == 401
            assert c.get("/v1/admin/settings", headers=_h(srv.pub)).status_code == 403
            assert _patch(c, srv.pub, {GLOBAL: 1}).status_code == 403
        assert _stored_rows(srv.db) == {}


# ── Mirrors keep the in-memory behaviour ────────────────────────


class TestMirror:
    def test_mirror_patch_is_in_memory_only(self, srv, monkeypatch):
        monkeypatch.setattr(app_module, "MIRROR_MODE", True)
        with srv.start() as c:
            assert _settings(c, srv.admin)["persistent"] is False
            r = _patch(c, srv.admin, {GLOBAL: "300GiB"})
            assert r.status_code == 200, r.text
            assert r.json()["persisted"] is False
            assert app_module.GLOBAL_CACHE_STORAGE_LIMIT_BYTES == 300 * GIB
            s = _settings(c, srv.admin)
            assert s[GLOBAL] == 300 * GIB
            assert s["settings"][GLOBAL]["source"] == "runtime"
            # There is no stored value to drop.
            assert _patch(c, srv.admin, {GLOBAL: None}).status_code == 422
        assert _stored_rows(srv.db) == {}

    def test_mirror_ignores_a_stored_value(self, srv, monkeypatch):
        with srv.start() as c:
            assert _patch(c, srv.admin, {GLOBAL: "300GiB"}).status_code == 200
        monkeypatch.setattr(app_module, "MIRROR_MODE", True)
        with srv.start() as c:
            s = _settings(c, srv.admin)
            assert s[GLOBAL] == 100 * GIB
            assert s["settings"][GLOBAL]["source"] == "default"
