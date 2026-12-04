"""A cross build's ``depends.host_tools`` install for the BUILD machine.

The fleet builder resolved a recipe's host_tools like its other deps, for the
job's target: vtk-python-cp312's ``python312`` arrived as its wasm bundle (the
target libpython) and ``cmake``/``ninja`` not at all, so no native interpreter
ever reached VTK's wrapping configure.  The recipe fell back to running
whatever ``cvcpkg`` was on the builder's PATH, which on star-01 could not start
(job 30322, 2026-11-30).  A cross job now installs its host tools for the host
into their own prefix, exported as CVC_HOST_PREFIX with its bin/ first on PATH,
as a local ``cvcpkg build`` does (builder._collect_host_tools).
"""

from __future__ import annotations

import io
import os
import signal
import sys
import tarfile
import threading
import time
from pathlib import Path

import httpx
import pytest
import yaml
from click.testing import CliRunner

from cvcpkg.builder import BuildContext, Recipe, _build_env
from cvcpkg.cli._builder import _host_tool_names

# -- the names ----------------------------------------------------------------


def test_host_tool_names_are_picked_by_the_target_and_deduplicated():
    depends = {
        "host_tools": [
            "cmake",
            {"name": "python312"},
            {"name": "wasmonly", "platforms": ["wasm", "wasm-mt"]},
            {"name": "winonly", "platforms": ["windows"]},
            "cmake",
        ],
        "build": [{"name": "notahosttool"}],
    }
    # A dep's `platforms` names the jobs it serves: the TARGET picks them.
    assert _host_tool_names(depends, "wasm-mt") == ["cmake", "python312", "wasmonly"]
    assert _host_tool_names(depends, "linux") == ["cmake", "python312"]
    assert _host_tool_names({}, "wasm") == []
    assert _host_tool_names(None, "wasm") == []


# -- the build and test environments -------------------------------------------


def _ctx(tmp_path, *, host_prefix):
    d = tmp_path / "recipes" / "tp"
    d.mkdir(parents=True)
    (d / "recipe.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "recipe": {"name": "tp", "upstream_version": "1.0.0", "cvc_revision": 1},
                "source": {"type": "none"},
                "build": {"matrix": [{"platform": "wasm-mt", "script": "build.sh"}]},
                "test": {"script": "test.sh"},
            }
        )
    )
    (d / "test.sh").write_text('#!/usr/bin/env bash\nenv > "$CVC_INSTALL_DIR/test-env.txt"\n')
    r = Recipe.load(d)
    work = tmp_path / "work"
    for sub in ("src", "build", "install"):
        (work / sub).mkdir(parents=True)
    ctx = BuildContext(
        recipe=r,
        platform="wasm-mt",
        config="release",
        link="static",
        prefix=tmp_path / "prefix",
        source_dir=work / "src",
        build_dir=work / "build",
        install_dir=work / "install",
        work_dir=work,
        host_platform="linux",
        host_prefix=host_prefix,
    )
    return ctx, r


def test_build_env_puts_the_host_prefix_first_and_exports_it(tmp_path):
    hp = tmp_path / "host"
    ctx, r = _ctx(tmp_path, host_prefix=hp)
    env = _build_env(ctx, r.build_matrix[0])
    assert env["CVC_HOST_PREFIX"] == str(hp.resolve())
    dirs = env["PATH"].split(os.pathsep)
    host_bin = str((hp / "bin").resolve())
    # Ahead of the deps prefix, whose bin/ holds the TARGET's python3.12.js.
    assert dirs.index(host_bin) < dirs.index(str((tmp_path / "prefix" / "bin").resolve()))
    # CVC_BUILD_PREFIX is unchanged: 900+ build scripts read src/<name> there.
    assert env["CVC_BUILD_PREFIX"] == str((tmp_path / "prefix").resolve())


def test_build_env_never_inherits_a_host_prefix(tmp_path, monkeypatch):
    monkeypatch.setenv("CVC_HOST_PREFIX", "/stale/from/the/builder")
    ctx, r = _ctx(tmp_path, host_prefix=None)
    env = _build_env(ctx, r.build_matrix[0])
    assert "CVC_HOST_PREFIX" not in env
    assert "/stale/from/the/builder" not in env["PATH"]


@pytest.mark.skipif(sys.platform == "win32", reason="runs a bash test script")
def test_test_env_mirrors_the_build_env(tmp_path):
    from cvcpkg.builder import run_test

    hp = tmp_path / "host"
    ctx, _ = _ctx(tmp_path, host_prefix=hp)
    run_test(ctx)
    dumped = dict(
        line.split("=", 1)
        for line in (ctx.install_dir / "test-env.txt").read_text().splitlines()
        if "=" in line
    )
    assert dumped["CVC_HOST_PREFIX"] == hp.as_posix()
    assert dumped["PATH"].split(os.pathsep)[0] == (hp / "bin").as_posix()


# -- the real `builder run` loop -----------------------------------------------


class _Resp:
    def __init__(self, status=200, data=None, content=b""):
        self.status_code = status
        self._data = {} if data is None else data
        self.content = content
        self.text = ""

    def json(self):
        return self._data


def _tgz(files: dict[str, str], top: str = "") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{rel}" if top else rel)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _recipe_bundle(name: str, doc: dict) -> bytes:
    body = {"schema_version": 1, "recipe": {"name": name, "upstream_version": "1.0"}, **doc}
    return _tgz({"recipe.yaml": yaml.safe_dump(body)}, top=name)


def _row(name, platform, arch, link, version="1.0+cvc.1"):
    return {
        "name": name,
        "version": version,
        "platform": platform,
        "arch": arch,
        "build_type": "release",
        "link": link,
        "archive_url": f"/v1/download/{name}-{platform}-{arch}.tar.gz",
        "yanked": False,
    }


# What the catalog holds: python312 for the target AND the host (different
# files, so a test can tell which landed where), cmake for the host only.
_PACKAGES = {
    "python312": [
        _row("python312", "wasm-mt", "wasm32", "static"),
        _row("python312", "linux", "x86_64", "shared"),
    ],
    "cmake": [_row("cmake", "linux", "x86_64", "shared")],
    "emsdk": [_row("emsdk", "linux", "x86_64", "shared")],
}
_ARCHIVES = {
    "python312-wasm-mt-wasm32.tar.gz": {"bin/python3.12.js": "wasm", "lib/libpython3.12.a": "a"},
    "python312-linux-x86_64.tar.gz": {"bin/python3.12": "native", "lib/libpython3.12.so": "so"},
    "cmake-linux-x86_64.tar.gz": {"bin/cmake": "cmake"},
    "emsdk-linux-x86_64.tar.gz": {"bin/emcc-from-emsdk": "emsdk"},
}


class _Server:
    """One job dispatched to builder #7, served from _PACKAGES/_ARCHIVES."""

    def __init__(self, job: dict, recipes: dict[str, dict]):
        self.lock = threading.Lock()
        self.status = "dispatched"
        self.job = job
        self.recipes = recipes
        self.downloads: list[str] = []

    def client_cls(self):
        server = self

        class _C:
            def __init__(self, *a, **k):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def close(self):
                pass

            def post(self, url, headers=None, **k):
                if url.endswith("/register"):
                    return _Resp(200, {"id": 7})
                if url.endswith("/v1/builds/1/claim"):
                    with server.lock:
                        server.status = "running"
                    return _Resp(200, {"id": 1, "status": "running", "builder_id": 7})
                if url.endswith("/v1/builds/1/fail") or url.endswith("/v1/builds/1/complete"):
                    with server.lock:
                        server.status = "done"
                return _Resp(200, {})

            def patch(self, url, headers=None, **k):
                return _Resp(200, {})

            def delete(self, url, headers=None, **k):
                return _Resp(200, {})

            def get(self, url, headers=None, params=None, **k):
                if url.endswith("/next-job"):
                    with server.lock:
                        if server.status == "dispatched":
                            return _Resp(200, dict(server.job, id=1, status="dispatched"))
                    time.sleep(0.05)
                    return _Resp(204)
                if "/v1/recipes/" in url:
                    name = url.rsplit("/", 1)[1]
                    if name in server.recipes:
                        return _Resp(200, content=_recipe_bundle(name, server.recipes[name]))
                    return _Resp(404)
                if "/v1/packages/" in url:
                    name = url.rsplit("/", 1)[1]
                    if name in _PACKAGES:
                        return _Resp(200, {"packages": _PACKAGES[name]})
                    return _Resp(200, {"packages": []})
                if "/v1/download/" in url:
                    fname = url.rsplit("/", 1)[1]
                    with server.lock:
                        server.downloads.append(fname)
                    return _Resp(200, content=_tgz(_ARCHIVES[fname]))
                return _Resp(404)

        return _C


def _run_builder(
    monkeypatch, tmp_path, job: dict, recipes: dict[str, dict]
) -> tuple[dict, _Server]:
    """Run `cvcpkg builder run` on *job*; return what pack_recipe was handed."""
    import cvcpkg.builder as builder_mod
    from cvcpkg.cli import cli

    monkeypatch.setattr(signal, "signal", lambda *a, **k: None)
    monkeypatch.setenv("CVCPKG_DRAIN_SETTLE_SECS", "0")
    monkeypatch.setenv("CVCPKG_TOKEN", "builder-token")
    server = _Server(job, recipes)
    monkeypatch.setattr(httpx, "Client", server.client_cls())

    seen: dict = {}

    def fake_pack(recipe_dir, **kw):
        seen.update(kw)
        seen["files"] = {
            key: sorted(
                str(p.relative_to(kw[key])).replace(os.sep, "/")
                for p in Path(kw[key]).rglob("*")
                if p.is_file()
            )
            for key in ("prefix", "host_prefix")
            if kw.get(key) is not None
        }
        raise RuntimeError("stop after looking")

    monkeypatch.setattr(builder_mod, "pack_recipe", fake_pack)
    argv = [
        "builder",
        "run",
        "--server",
        "http://test",
        "--name",
        "cross-probe",
        "--platform",
        "linux",
        "--arch",
        "x86_64",
        "--no-websocket",
        "--no-auto-capabilities",
        "--no-free-disk",
        "--work-dir",
        str(tmp_path / "wd"),
        "--recipe-cache-dir",
        str(tmp_path / "rc"),
        "--pidfile",
        str(tmp_path / "b.pid"),
        "--max-runtime",
        "2",
    ]
    result = CliRunner().invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert "files" in seen, "the job never reached the build step:\n" + result.output
    return seen, server


_VPY = {
    "depends": {
        "runtime": ["python312"],
        "host_tools": ["cmake", "python312"],
    }
}
_WASM_JOB = {
    "recipe_name": "vpy",
    "platform": "wasm-mt",
    "arch": "wasm32",
    "config": "release",
    "link": "static",
    "org_slug": "",
}


def test_cross_job_installs_its_host_tools_natively_beside_the_target_deps(monkeypatch, tmp_path):
    seen, _ = _run_builder(monkeypatch, tmp_path, _WASM_JOB, {"vpy": _VPY})
    host = seen["files"]["host_prefix"]
    deps = seen["files"]["prefix"]
    # The native interpreter and cmake run on this machine ...
    assert "bin/python3.12" in host and "bin/cmake" in host
    # ... the target's python312 stays the wasm bundle, in the deps prefix ...
    assert "bin/python3.12.js" in deps and "bin/python3.12" not in deps
    # ... and the two never mix.
    assert "bin/python3.12.js" not in host
    assert seen["host_platform"] == "linux"


def test_native_job_gets_no_host_prefix(monkeypatch, tmp_path):
    job = dict(_WASM_JOB, platform="linux", arch="x86_64", link="shared")
    seen, server = _run_builder(monkeypatch, tmp_path, job, {"vpy": _VPY})
    assert seen.get("host_prefix") is None
    assert "bin/python3.12" in seen["files"]["prefix"]
    # Each dep once, for linux: nothing was fetched a second time for a host.
    assert server.downloads.count("python312-linux-x86_64.tar.gz") == 1


@pytest.mark.skipif(sys.platform == "win32", reason="the toolchain cache symlinks into the prefix")
def test_a_cross_toolchain_host_tool_installs_as_a_toolchain_only(monkeypatch, tmp_path):
    recipes = {
        "vpy": {"depends": {"host_tools": ["emsdk", "cmake"]}},
        "emsdk": {"cross_toolchain": {"target_platforms": ["wasm", "wasm-mt"], "env": {}}},
    }
    seen, server = _run_builder(monkeypatch, tmp_path, _WASM_JOB, recipes)
    # _install_cross_toolchains fetched it once; the host tools did not again.
    assert server.downloads.count("emsdk-linux-x86_64.tar.gz") == 1
    assert "bin/emcc-from-emsdk" not in seen["files"]["host_prefix"]
    assert "bin/cmake" in seen["files"]["host_prefix"]
