# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""`cvcpkg server settings show|set|unset` and `cvcpkg org set-storage-limit`.

The first group fakes the HTTP layer to pin the requests the commands send; the
last test drives the commands against a real sqlite-backed server.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from cvcpkg.cli import _server, cli

GIB = 1024**3
GLOBAL = "global_cache_storage_limit_bytes"
ORG = "org_storage_limit_bytes"
SRV = ["--server", "https://s.example", "--token", "cvctok_admin"]


@pytest.fixture()
def runner(monkeypatch):
    monkeypatch.delenv("CVCPKG_TOKEN", raising=False)
    monkeypatch.delenv("CVCPKG_SERVER_URL", raising=False)
    monkeypatch.setenv("CVCPKG_CREDENTIALS_FILE", "/nonexistent-credentials-xyz.yaml")
    return CliRunner()


@pytest.fixture()
def calls(monkeypatch):
    """Record every _api_request; answer from ``replies`` by (method, path suffix)."""
    rec = SimpleNamespace(calls=[], replies={})

    def fake(method, url, token, **kw):
        rec.calls.append(SimpleNamespace(method=method, url=url, token=token, kw=kw))
        for (m, suffix), reply in rec.replies.items():
            if m == method and url.endswith(suffix):
                return reply
        return {}

    monkeypatch.setattr(_server, "_api_request", fake)
    return rec


_REPORT = {
    GLOBAL: 300 * GIB,
    ORG: 10 * GIB,
    "max_upload_bytes": 4 * GIB,
    "rate_limit_rpm": 300,
    "persistent": True,
    "settings": {
        GLOBAL: {
            "value": 300 * GIB,
            "source": "db",
            "env_var": "CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES",
            "updated_at": "2026-12-13T20:00:00+00:00",
            "updated_by": "joe",
            "fallback": {"value": 250 * GIB, "source": "env"},
        },
        ORG: {
            "value": 10 * GIB,
            "source": "default",
            "env_var": "CVCPKG_ORG_STORAGE_LIMIT_BYTES",
        },
    },
}


def test_show_prints_values_and_sources(runner, calls):
    calls.replies[("get", "/v1/admin/settings")] = _REPORT
    res = runner.invoke(cli, ["server", "settings", "show", *SRV])
    assert res.exit_code == 0, res.output
    assert calls.calls[0].method == "get"
    assert calls.calls[0].token == "cvctok_admin"
    out = res.output
    assert "stored in the server's database" in out
    assert f"300.0 GiB ({300 * GIB} bytes)" in out
    assert "source:  db (set by joe at 2026-12-13T20:00:00+00:00)" in out
    assert f"would fall back to 250.0 GiB ({250 * GIB} bytes) (env," in out
    assert "source:  default" in out
    assert "rate_limit_rpm:   300" in out


def test_show_json_is_the_servers_json(runner, calls):
    calls.replies[("get", "/v1/admin/settings")] = _REPORT
    res = runner.invoke(cli, ["server", "settings", "show", "--json", *SRV])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output) == _REPORT


def test_show_on_a_mirror_and_on_an_older_server(runner, calls):
    calls.replies[("get", "/v1/admin/settings")] = {
        **_REPORT,
        "persistent": False,
        "settings": {
            GLOBAL: {"value": 5, "source": "runtime", "env_var": "X"},
            ORG: {"value": 0, "source": "env", "env_var": "CVCPKG_ORG_STORAGE_LIMIT_BYTES"},
        },
    }
    res = runner.invoke(cli, ["server", "settings", "show", *SRV])
    assert res.exit_code == 0, res.output
    assert "lasts until restart" in res.output
    assert "source:  runtime" in res.output
    assert "source:  env (CVCPKG_ORG_STORAGE_LIMIT_BYTES)" in res.output

    # A server from before stored settings has only the flat values.
    calls.replies[("get", "/v1/admin/settings")] = {GLOBAL: 0, ORG: 10 * GIB}
    res = runner.invoke(cli, ["server", "settings", "show", *SRV])
    assert res.exit_code == 0, res.output
    assert "predates stored settings" in res.output
    assert "unlimited" in res.output
    assert "source:  ?" in res.output


@pytest.mark.parametrize(
    "key,size,want_key,want",
    [
        (GLOBAL, "250GiB", GLOBAL, 250 * GIB),
        ("global-cache-storage-limit-bytes", "250GB", GLOBAL, 250 * GIB),
        (ORG, "1073741824", ORG, GIB),
        (GLOBAL, "0", GLOBAL, 0),
    ],
)
def test_set_sends_bytes(runner, calls, key, size, want_key, want):
    calls.replies[("patch", "/v1/admin/settings")] = {
        "updated": {want_key: want},
        "persisted": True,
    }
    res = runner.invoke(cli, ["server", "settings", "set", key, size, *SRV])
    assert res.exit_code == 0, res.output
    (call,) = calls.calls
    assert call.method == "patch"
    assert call.url == "https://s.example/v1/admin/settings"
    assert call.kw["json"] == {want_key: want}
    assert "stored in the database" in res.output


def test_set_says_when_the_change_is_not_stored(runner, calls):
    calls.replies[("patch", "/v1/admin/settings")] = {"persisted": False}
    res = runner.invoke(cli, ["server", "settings", "set", GLOBAL, "1GiB", *SRV])
    assert res.exit_code == 0, res.output
    assert "until the server restarts" in res.output


@pytest.mark.parametrize("key,size", [("typo_limit", "1GiB"), (GLOBAL, "lots"), (GLOBAL, "-1")])
def test_set_rejects_bad_input_before_calling(runner, calls, key, size):
    res = runner.invoke(cli, ["server", "settings", "set", key, size, *SRV])
    assert res.exit_code == 2, res.output
    assert calls.calls == []


def test_set_needs_a_token(runner, calls):
    res = runner.invoke(
        cli, ["server", "settings", "set", GLOBAL, "1GiB", "--server", "https://s.example"]
    )
    assert res.exit_code == 2
    assert calls.calls == []


def test_unset_sends_null_then_reports(runner, calls):
    calls.replies[("get", "/v1/admin/settings")] = {
        **_REPORT,
        GLOBAL: 250 * GIB,
        "settings": {GLOBAL: {"value": 250 * GIB, "source": "env"}},
    }
    res = runner.invoke(cli, ["server", "settings", "unset", GLOBAL, *SRV])
    assert res.exit_code == 0, res.output
    assert [c.method for c in calls.calls] == ["patch", "get"]
    assert calls.calls[0].kw["json"] == {GLOBAL: None}
    assert f"now 250.0 GiB ({250 * GIB} bytes) (env)" in res.output


def test_org_set_storage_limit(runner, calls):
    calls.replies[("patch", "/v1/orgs/cvc")] = {
        "slug": "cvc",
        "storage_limit_bytes": 50 * GIB,
        "storage_used_bytes": 31 * GIB,
    }
    res = runner.invoke(cli, ["org", "set-storage-limit", "cvc", "50GiB", *SRV])
    assert res.exit_code == 0, res.output
    (call,) = calls.calls
    assert call.method == "patch"
    assert call.url == "https://s.example/v1/orgs/cvc"
    assert call.kw["json"] == {"storage_limit_bytes": 50 * GIB}
    assert f"'cvc' storage limit to 50.0 GiB ({50 * GIB} bytes); 31.0 GiB used." in res.output


def test_org_set_storage_limit_rejects_a_bad_size(runner, calls):
    res = runner.invoke(cli, ["org", "set-storage-limit", "cvc", "big", *SRV])
    assert res.exit_code == 2, res.output
    assert calls.calls == []


# ── Against a real server ───────────────────────────────────────


def test_commands_against_a_real_server(tmp_path, monkeypatch, runner):
    pytest.importorskip("fastapi", reason="server extras not installed")
    pytest.importorskip("aiosqlite", reason="aiosqlite required for DB tests")
    import click
    from fastapi.testclient import TestClient

    from cvcpkg.server import app as app_module
    from cvcpkg.server.app import create_app
    from cvcpkg.server.db import create_tables, dispose_engine, init_db
    from cvcpkg.server.db_stores import DbTokenStore
    from cvcpkg.server.models import TokenRole

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'cli.db').as_posix()}"
    monkeypatch.setenv("CVCPKG_DATABASE_URL", db_url)
    monkeypatch.delenv("CVCPKG_MIRROR_MODE", raising=False)
    monkeypatch.setattr(app_module, "MIRROR_MODE", False)
    monkeypatch.setattr(app_module, "GLOBAL_CACHE_STORAGE_LIMIT_BYTES", 250 * GIB)
    monkeypatch.setattr(app_module, "ORG_STORAGE_LIMIT_BYTES", 10 * GIB)
    monkeypatch.setattr(app_module, "_SERVER_SETTING_SOURCES", {GLOBAL: "env", ORG: "default"})

    async def _seed():
        init_db(db_url)
        await create_tables()
        store = DbTokenStore(tmp_path)
        admin = await store.create("cli-admin", TokenRole.admin)
        pub = await store.create("cli-pub", TokenRole.publisher)
        await dispose_engine()
        return admin, pub

    admin, pub = asyncio.run(_seed())

    with TestClient(create_app(state_dir=tmp_path)) as client:

        def via_client(method, url, token, **kw):
            path = url.split("https://s.example", 1)[1]
            r = client.request(
                method.upper(), path, headers={"Authorization": f"Bearer {token}"}, **kw
            )
            if r.status_code >= 400:
                raise click.ClickException(f"server returned {r.status_code}: {r.text}")
            return r.json()

        monkeypatch.setattr(_server, "_api_request", via_client)
        srv = ["--server", "https://s.example", "--token", admin]

        res = runner.invoke(cli, ["server", "settings", "set", GLOBAL, "300GiB", *srv])
        assert res.exit_code == 0, res.output
        assert "stored in the database" in res.output

        res = runner.invoke(cli, ["server", "settings", "show", *srv])
        assert res.exit_code == 0, res.output
        assert "source:  db (set by cli-admin" in res.output
        assert f"would fall back to 250.0 GiB ({250 * GIB} bytes) (env," in res.output

        res = runner.invoke(cli, ["server", "settings", "unset", GLOBAL, *srv])
        assert res.exit_code == 0, res.output
        assert f"now 250.0 GiB ({250 * GIB} bytes) (env)" in res.output

        # A publisher token is refused (admin only).
        res = runner.invoke(
            cli,
            [
                "server",
                "settings",
                "set",
                ORG,
                "1GiB",
                "--server",
                "https://s.example",
                "--token",
                pub,
            ],
        )
        assert res.exit_code == 1
        assert "403" in res.output

        r = client.post(
            "/v1/orgs",
            json={"slug": "cvc", "display_name": "CVC"},
            headers={"Authorization": f"Bearer {pub}"},
        )
        assert r.status_code in (200, 201), r.text
        res = runner.invoke(cli, ["org", "set-storage-limit", "cvc", "50GiB", *srv])
        assert res.exit_code == 0, res.output
        assert "0 B used" in res.output
        got = client.get("/v1/orgs/cvc", headers={"Authorization": f"Bearer {admin}"}).json()
        assert got["org"]["storage_limit_bytes"] == 50 * GIB
