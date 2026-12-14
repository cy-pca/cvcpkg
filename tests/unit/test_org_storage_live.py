# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""An org's cap counts its live (non-yanked) bytes, as the global cap does.

Before, an org's usage was a counter that publish raised and only a real
delete lowered, so yanking freed room under the global cap but none under the
org's: an org at its cap could not get room back by yanking old rebuilds.
"""

from __future__ import annotations

import asyncio
import hashlib
import io

import pytest

fastapi = pytest.importorskip("fastapi", reason="server extras not installed")
aiosqlite = pytest.importorskip("aiosqlite", reason="aiosqlite required for DB tests")

from fastapi.testclient import TestClient

from cvcpkg.server import app as app_module
from cvcpkg.server.app import create_app
from cvcpkg.server.models import TokenRole

SIZE = 1000


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'orgcap.db').as_posix()}"
    monkeypatch.setenv("CVCPKG_DATABASE_URL", db_url)
    monkeypatch.delenv("CVCPKG_MIRROR_MODE", raising=False)
    monkeypatch.setattr(app_module, "MIRROR_MODE", False)

    from cvcpkg.server.db import create_tables, dispose_engine, init_db
    from cvcpkg.server.db_stores import DbTokenStore

    async def _seed():
        init_db(db_url)
        await create_tables()
        store = DbTokenStore(tmp_path)
        admin = await store.create("cap-admin", TokenRole.admin)
        pub = await store.create("cap-pub", TokenRole.publisher)
        await dispose_engine()
        return admin, pub

    admin, pub = asyncio.run(_seed())
    with TestClient(create_app(state_dir=tmp_path)) as client:
        r = client.post("/v1/orgs", json={"slug": "acme", "display_name": "A"}, headers=_h(pub))
        assert r.status_code in (200, 201), r.text
        # Room for two bundles of SIZE bytes, not three.
        r = client.patch(
            "/v1/orgs/acme", json={"storage_limit_bytes": 2 * SIZE + 10}, headers=_h(admin)
        )
        assert r.status_code == 200, r.text
        yield client, admin, pub


def _h(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def _publish(client, tok, name, *, chunked=False):
    content = name.encode() * (SIZE // len(name)) + b"x" * (SIZE % len(name))
    assert len(content) == SIZE
    params = {"name": name, "version": "1.0", "platform": "linux", "arch": "x86_64", "org": "acme"}
    if not chunked:
        return client.post(
            "/v1/publish",
            params=params,
            files={"file": (f"{name}-1.0.tar.zst", io.BytesIO(content))},
            headers=_h(tok),
        )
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


def _used(client, tok) -> int:
    return client.get("/v1/orgs/acme", headers=_h(tok)).json()["org"]["storage_used_bytes"]


@pytest.mark.parametrize("chunked", [False, True], ids=["publish", "chunked"])
def test_yank_frees_room_under_the_org_cap(env, chunked):
    client, admin, pub = env
    assert _publish(client, pub, "aaa", chunked=chunked).status_code == 200
    assert _publish(client, pub, "bbb", chunked=chunked).status_code == 200
    assert _used(client, pub) == 2 * SIZE

    r = _publish(client, pub, "ccc", chunked=chunked)
    assert r.status_code == 413, r.text
    assert "organization 'acme' storage limit exceeded" in r.text

    # Yanking one bundle gives its bytes back at once.
    assert client.post("/v1/packages/aaa/1.0/yank", headers=_h(admin)).status_code == 200
    assert _used(client, pub) == SIZE
    assert _publish(client, pub, "ccc", chunked=chunked).status_code == 200
    assert _used(client, pub) == 2 * SIZE


def test_unyank_takes_the_bytes_back(env):
    client, admin, pub = env
    assert _publish(client, pub, "aaa").status_code == 200
    assert _publish(client, pub, "bbb").status_code == 200
    assert client.post("/v1/packages/aaa/1.0/yank", headers=_h(admin)).status_code == 200
    assert _publish(client, pub, "ccc").status_code == 200

    # Unyank is not refused for going over the cap (the global cap does not
    # refuse one either); the org is over until something is yanked or deleted.
    assert client.post("/v1/packages/aaa/1.0/unyank", headers=_h(admin)).status_code == 200
    assert _used(client, pub) == 3 * SIZE
    assert _publish(client, pub, "ddd").status_code == 413
    # Listing reports the same live figure to admins.
    orgs = client.get("/v1/orgs", headers=_h(admin)).json()["organizations"]
    assert {o["slug"]: o["storage_used_bytes"] for o in orgs} == {"acme": 3 * SIZE}


def test_delete_after_yank_does_not_count_twice(env):
    client, admin, pub = env
    assert _publish(client, pub, "aaa").status_code == 200
    assert _publish(client, pub, "bbb").status_code == 200
    assert client.post("/v1/packages/aaa/1.0/yank", headers=_h(admin)).status_code == 200
    assert client.delete("/v1/packages/aaa/1.0", headers=_h(admin)).status_code == 200
    assert _used(client, pub) == SIZE
    assert client.delete("/v1/packages/bbb/1.0", headers=_h(admin)).status_code == 200
    assert _used(client, pub) == 0
