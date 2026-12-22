# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Tests for package lifecycle hooks (cvcpkg.lifecycle, install --param,
uninstall's damage report, prompt and --yes).

The bundle under test carries three hook scripts and a recipe copy with a
``lifecycle:`` block, as a packed bundle would.  Its install hook creates a
"resource" outside the prefix (a file under tmp_path named by a parameter),
its plan hook describes it, and its uninstall hook deletes it, so the tests
can see the external effect come and go.  Installs go through the real CLI
against a local file:// catalog.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest
import yaml

from cvcpkg.cli import main
from cvcpkg.lifecycle import Lifecycle, LifecycleError, parse_param_args

INSTALL_SH = """\
set -eu
mkdir -p "$CVC_PARAM_WORLD"
printf '%s\\n' "$CVC_PARAM_NAME" > "$CVC_PARAM_WORLD/$CVC_PARAM_NAME.vm"
env | grep '^CVC_' | sort > "$CVC_PARAM_WORLD/install.env"
"""
PLAN_SH = """\
set -eu
echo "instance $CVC_PARAM_NAME in $CVC_PARAM_WORLD, and its data"
"""
UNINSTALL_SH = """\
set -eu
[ -z "${FAIL_TEARDOWN:-}" ] || exit 7
rm -f "$CVC_PARAM_WORLD/$CVC_PARAM_NAME.vm"
"""


def _recipe(lifecycle: dict) -> dict:
    return {
        "schema_version": 1,
        "recipe": {"name": "vmpkg", "upstream_version": "1.0.0", "cvc_revision": 1},
        "source": {"type": "none"},
        "build": {"matrix": [{"platform": "any", "script": "build.sh"}]},
        "package": {"files": ["libexec/vmpkg/"]},
        "lifecycle": lifecycle,
    }


LIFECYCLE = {
    "params": [
        {"name": "name", "default": "vm-a", "pattern": "^[a-z][a-z0-9-]*$"},
        {"name": "world", "description": "where the fake instances live"},
    ],
    "install": "libexec/vmpkg/install.sh",
    "plan": "libexec/vmpkg/plan.sh",
    "uninstall": "libexec/vmpkg/uninstall.sh",
}


def _bundle(tmp_path: Path, lifecycle: dict = LIFECYCLE) -> tuple[Path, dict]:
    manifest = {
        "schema_version": 3,
        "bundle": {
            "name": "vmpkg",
            "version": "1.0.0+cvc.1",
            "upstream_version": "1.0.0",
            "cvc_revision": 1,
            "platform": "any",
            "arch": "noarch",
            "build_type": "none",
            "link": "none",
        },
        "contents": {"description": "test", "files": ["libexec/vmpkg/install.sh"]},
        "dependencies": {"required": []},
        "integrity": {"sha256": "", "size_bytes": 0, "built_at": ""},
    }
    files = {
        "libexec/vmpkg/install.sh": INSTALL_SH,
        "libexec/vmpkg/plan.sh": PLAN_SH,
        "libexec/vmpkg/uninstall.sh": UNINSTALL_SH,
        "share/libcvc-deps/vmpkg/manifest.yaml": yaml.safe_dump(manifest),
        "share/libcvc-deps/vmpkg/recipe/recipe.yaml": yaml.safe_dump(_recipe(lifecycle)),
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o755 if rel.endswith(".sh") else 0o644
            tf.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    archive = tmp_path / "dist" / "vmpkg-1.0.0+cvc.1-any-noarch-none-none.tar.gz"
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(raw)
    row = {
        "name": "vmpkg",
        "version": "1.0.0+cvc.1",
        "platform": "any",
        "arch": "noarch",
        "build_type": "none",
        "link": "none",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size_bytes": len(raw),
        "archive_url": archive.as_uri(),
        "required_deps": [],
    }
    return archive, row


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CVCPKG_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("CVCPKG_SERVER_URL", raising=False)
    _archive, row = _bundle(tmp_path)
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"schema_version": 1, "revision": 1, "bundles": [row]}))
    return {
        "prefix": tmp_path / "prefix",
        "world": tmp_path / "world",
        "catalog": catalog,
    }


def _install(env, *params: str) -> int:
    args = ["install", "vmpkg", "--catalog", str(env["catalog"]), "--prefix", str(env["prefix"])]
    for p in params:
        args += ["--param", p]
    return main(args)


def _state(env) -> dict:
    return yaml.safe_load(
        (env["prefix"] / "share" / "libcvc-deps" / "vmpkg" / "lifecycle.yaml").read_text()
    )


# ── parameters ──────────────────────────────────────────────────


class TestParams:
    def test_defaults_patterns_and_required(self):
        lc = Lifecycle.from_dict("vmpkg", LIFECYCLE)
        assert lc.resolve({"world": "/w"}) == {"name": "vm-a", "world": "/w"}
        with pytest.raises(LifecycleError, match="world is required"):
            lc.resolve({})
        with pytest.raises(LifecycleError, match="does not match"):
            lc.resolve({"world": "/w", "name": "Bad_Name"})
        with pytest.raises(LifecycleError, match="unknown parameter"):
            lc.resolve({"world": "/w", "nmae": "x"})

    def test_scripts_must_stay_in_the_prefix(self):
        for bad in (
            "/usr/bin/evil",
            "../outside.sh",
            "C:\\evil.sh",
            "\\\\host\\share\\x.sh",
            "a/../../b.sh",
        ):
            with pytest.raises(LifecycleError, match="relative to the prefix"):
                Lifecycle.from_dict("vmpkg", {**LIFECYCLE, "install": bad})

    def test_parse_param_args(self):
        assert parse_param_args(("a:x=1", "y=2"), ["a", "b"]) == {
            "a": {"x": "1", "y": "2"},
            "b": {"y": "2"},
        }
        assert parse_param_args(("x=a=b",), ["a"]) == {"a": {"x": "a=b"}}
        with pytest.raises(LifecycleError, match="expected"):
            parse_param_args(("novalue",), ["a"])
        with pytest.raises(LifecycleError, match="not being installed"):
            parse_param_args(("c:x=1",), ["a"])


# ── install ─────────────────────────────────────────────────────


class TestInstallHook:
    def test_runs_with_params_and_records_them(self, env):
        assert _install(env, f"world={env['world']}", "vmpkg:name=vm-b") == 0
        assert (env["world"] / "vm-b.vm").read_text() == "vm-b\n"
        seen = (env["world"] / "install.env").read_text()
        assert f"CVC_PREFIX={env['prefix'].resolve()}" in seen
        assert "CVC_LIFECYCLE_PHASE=install" in seen
        assert "CVC_PACKAGE=vmpkg" in seen
        state = _state(env)
        assert state["status"] == "installed"
        assert state["params"] == {"name": "vm-b", "world": str(env["world"])}

    def test_required_param_missing_fails(self, env, capsys):
        assert _install(env) != 0
        assert "world is required" in capsys.readouterr().err

    def test_unknown_param_is_refused_not_dropped(self, env, capsys):
        assert _install(env, f"world={env['world']}", "wrold=x") != 0
        assert "'wrold'" in capsys.readouterr().err

    def test_reinstall_keeps_recorded_values(self, env, capsys):
        assert _install(env, f"world={env['world']}", "name=vm-b") == 0
        (env["world"] / "vm-b.vm").unlink()
        assert _install(env) == 0  # no --param: the recorded values are used
        assert (env["world"] / "vm-b.vm").exists()
        assert not (env["world"] / "vm-a.vm").exists()

    def test_reinstall_refuses_a_changed_value(self, env, capsys):
        assert _install(env, f"world={env['world']}", "name=vm-b") == 0
        assert _install(env, "name=vm-c") != 0
        err = capsys.readouterr().err
        assert "already installed here with name='vm-b'" in err
        assert not (env["world"] / "vm-c.vm").exists()


# ── uninstall ───────────────────────────────────────────────────


def _uninstall(env, *extra: str) -> int:
    return main(["uninstall", "vmpkg", "--prefix", str(env["prefix"]), *extra])


class TestUninstallHook:
    def test_without_a_terminal_it_needs_yes(self, env, capsys):
        assert _install(env, f"world={env['world']}") == 0
        capsys.readouterr()
        assert _uninstall(env) != 0
        out = capsys.readouterr()
        assert f"instance vm-a in {env['world']}, and its data" in out.out
        assert "--yes" in out.err
        assert (env["world"] / "vm-a.vm").exists()
        assert (env["prefix"] / "libexec" / "vmpkg" / "install.sh").exists()

    def test_dry_run_shows_the_plan_and_changes_nothing(self, env, capsys):
        assert _install(env, f"world={env['world']}") == 0
        capsys.readouterr()
        assert _uninstall(env, "--dry-run") == 0
        assert "instance vm-a" in capsys.readouterr().out
        assert (env["world"] / "vm-a.vm").exists()

    def test_yes_tears_down_then_removes_files(self, env, capsys):
        assert _install(env, f"world={env['world']}") == 0
        assert _uninstall(env, "-y") == 0
        assert not (env["world"] / "vm-a.vm").exists()
        assert not (env["prefix"] / "libexec" / "vmpkg").exists()
        assert not (env["prefix"] / "share" / "libcvc-deps" / "vmpkg" / "lifecycle.yaml").exists()

    def test_failed_teardown_keeps_the_package(self, env, capsys, monkeypatch):
        assert _install(env, f"world={env['world']}") == 0
        monkeypatch.setenv("FAIL_TEARDOWN", "1")
        assert _uninstall(env, "--yes") != 0
        assert "exited 7" in capsys.readouterr().err
        assert (env["prefix"] / "libexec" / "vmpkg" / "uninstall.sh").exists()
        assert _state(env)["status"] == "uninstall-failed"
        monkeypatch.delenv("FAIL_TEARDOWN")
        assert _uninstall(env, "--yes") == 0  # and a re-run finishes it
        assert not (env["world"] / "vm-a.vm").exists()

    @pytest.mark.parametrize("answer, removed", [(False, False), (True, True)])
    def test_terminal_prompt(self, env, monkeypatch, answer, removed):
        assert _install(env, f"world={env['world']}") == 0
        monkeypatch.setattr("sys.stdin.isatty", lambda: True)
        asked = []

        def confirm(text, default=False):
            asked.append(text)
            return answer

        monkeypatch.setattr("click.confirm", confirm)
        assert (_uninstall(env) == 0) is removed
        assert asked
        assert (env["world"] / "vm-a.vm").exists() is not removed
