# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Package lifecycle hooks: effects outside the prefix, created on install and
removed on uninstall.

A recipe's ``lifecycle:`` block names three scripts, each a path relative to
the install prefix (so they ship in the bundle, inside what its sha256 and
signature cover), and the parameters an install may set:

.. code-block:: yaml

    lifecycle:
      params:
        - name: vm_name
          default: nbx-test
          pattern: "^[a-z][a-z0-9-]{0,62}$"
          description: Incus instance name
      install: libexec/netbox-vm/install.sh      # after the files are in place
      plan: libexec/netbox-vm/plan.sh            # prints what uninstall would destroy
      uninstall: libexec/netbox-vm/uninstall.sh  # before the files are removed

``cvcpkg install`` reads the block from the recipe copy every bundle carries
(``share/libcvc-deps/<name>/recipe/recipe.yaml``), resolves ``--param``
values against it, records them in ``share/libcvc-deps/<name>/lifecycle.yaml``
and runs ``install``.  ``cvcpkg uninstall`` runs ``plan`` with the recorded
values and shows its output as the damage report, asks before going on (unless
``--yes``), then runs ``uninstall`` and only then removes the files.

Scripts run under bash with ``CVC_PREFIX``, ``CVC_PACKAGE``,
``CVC_LIFECYCLE_PHASE`` (install / plan / uninstall) and one
``CVC_PARAM_<NAME>`` per parameter (upper-cased), with cvcpkg's credentials
scrubbed from the environment.  This is the imperative ``script:`` /
``teardown:`` slot of docs/roadmap/config-management.md, without the typed
``state:`` resources or a ``prefix.db``.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

import yaml

_PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


class LifecycleError(Exception):
    """A lifecycle block, parameter or script failed."""


def _inside_prefix(script: str) -> bool:
    """True for a relative path that cannot climb out of the prefix, judged by
    POSIX and Windows rules both: a recipe is written once for every host, and
    ``/usr/bin/x`` is not absolute to Windows (no drive) nor ``C:\\x`` to POSIX."""
    posix, win = PurePosixPath(script), PureWindowsPath(script)
    if posix.is_absolute() or win.is_absolute() or win.drive or win.root:
        return False
    return ".." not in posix.parts and ".." not in win.parts


@dataclass
class Param:
    name: str
    default: str | None = None
    pattern: str | None = None
    description: str = ""

    @property
    def required(self) -> bool:
        return self.default is None


@dataclass
class Lifecycle:
    package: str
    params: list[Param] = field(default_factory=list)
    install: str | None = None
    plan: str | None = None
    uninstall: str | None = None

    @classmethod
    def from_dict(cls, package: str, raw: dict) -> Lifecycle:
        params = []
        for p in raw.get("params") or []:
            name = str(p.get("name", ""))
            if not _PARAM_NAME.match(name):
                raise LifecycleError(f"{package}: bad lifecycle param name {name!r}")
            default = p.get("default")
            params.append(
                Param(
                    name=name,
                    default=None if default is None else str(default),
                    pattern=p.get("pattern"),
                    description=str(p.get("description", "")),
                )
            )
        lc = cls(
            package=package,
            params=params,
            install=raw.get("install"),
            plan=raw.get("plan"),
            uninstall=raw.get("uninstall"),
        )
        for script in (lc.install, lc.plan, lc.uninstall):
            if script is not None and not _inside_prefix(script):
                raise LifecycleError(
                    f"{package}: lifecycle script {script!r} must be relative to the prefix"
                )
        return lc

    def resolve(self, given: dict[str, str]) -> dict[str, str]:
        """Validate *given* values and fill defaults; every param gets a value."""
        known = {p.name: p for p in self.params}
        unknown = sorted(set(given) - set(known))
        if unknown:
            listing = ", ".join(sorted(known)) or "(none)"
            raise LifecycleError(
                f"{self.package}: unknown parameter(s) {', '.join(unknown)}; it takes: {listing}"
            )
        values: dict[str, str] = {}
        for p in self.params:
            value = given.get(p.name, p.default)
            if value is None:
                raise LifecycleError(
                    f"{self.package}: parameter {p.name} is required"
                    + (f" ({p.description})" if p.description else "")
                    + f"; pass --param {self.package}:{p.name}=VALUE"
                )
            if p.pattern and not re.fullmatch(p.pattern, value):
                raise LifecycleError(
                    f"{self.package}: {p.name}={value!r} does not match {p.pattern!r}"
                )
            values[p.name] = value
        return values


def _meta_dir(prefix: Path, package: str) -> Path:
    return prefix / "share" / "libcvc-deps" / package


def state_path(prefix: Path, package: str) -> Path:
    return _meta_dir(prefix, package) / "lifecycle.yaml"


def load_lifecycle(prefix: Path, package: str) -> Lifecycle | None:
    """The package's lifecycle block, from the recipe copy its bundle installed."""
    recipe = _meta_dir(prefix, package) / "recipe" / "recipe.yaml"
    if not recipe.is_file():
        return None
    raw = yaml.safe_load(recipe.read_text(encoding="utf-8")) or {}
    block = raw.get("lifecycle")
    if not block:
        return None
    return Lifecycle.from_dict(package, block)


def read_state(prefix: Path, package: str) -> dict | None:
    path = state_path(prefix, package)
    if not path.is_file():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def write_state(prefix: Path, package: str, params: dict[str, str], status: str) -> None:
    import datetime

    path = state_path(prefix, package)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(
            {
                "package": package,
                "status": status,
                "params": params,
                "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def parse_param_args(args: tuple[str, ...], packages: list[str]) -> dict[str, dict[str, str]]:
    """``--param [PKG:]KEY=VALUE`` values, per package.

    Without ``PKG:`` the value goes to every named package; resolve() later
    rejects it for a package that declares no such parameter, so an unscoped
    --param is only safe when one package takes it.
    """
    out: dict[str, dict[str, str]] = {}
    for arg in args:
        key, sep, value = arg.partition("=")
        if not sep or not key:
            raise LifecycleError(f"--param {arg!r}: expected [PKG:]KEY=VALUE")
        pkg, colon, name = key.rpartition(":")
        targets = [pkg] if colon else packages
        if colon and pkg not in packages:
            raise LifecycleError(f"--param {arg!r}: {pkg} is not being installed")
        for t in targets:
            out.setdefault(t, {})[name] = value
    return out


def run_script(
    prefix: Path,
    lc: Lifecycle,
    phase: str,
    params: dict[str, str],
    *,
    capture: bool = False,
) -> subprocess.CompletedProcess:
    """Run the *phase* script (install, plan or uninstall) of *lc*."""
    rel = getattr(lc, phase)
    if rel is None:
        raise LifecycleError(f"{lc.package}: no lifecycle {phase} script")
    script = prefix / rel
    if not script.is_file():
        raise LifecycleError(f"{lc.package}: lifecycle {phase} script {script} is missing")
    from cvcpkg.builder import BuildError, _find_bash
    from cvcpkg.tokenenv import scrub_token_env

    try:
        # Git for Windows' bash, not System32's WSL stub, on Windows.
        bash = _find_bash()
    except BuildError as exc:
        raise LifecycleError(f"{lc.package}: lifecycle scripts need bash: {exc}") from exc
    env = os.environ.copy()
    scrub_token_env(env)
    env["CVC_PREFIX"] = str(prefix)
    env["CVC_PACKAGE"] = lc.package
    env["CVC_LIFECYCLE_PHASE"] = phase
    for name, value in params.items():
        env[f"CVC_PARAM_{name.upper()}"] = value
    return subprocess.run(
        [bash, str(script)],
        cwd=str(prefix),
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=capture,
        text=True,
        check=False,
    )
