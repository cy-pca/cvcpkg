# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Shared CLI option decorators and utility functions."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from cvcpkg.manifest import CatalogEntry, ComponentReq

# ── Shared option decorators ────────────────────────────────────
#
# These are reusable click.option decorators applied to multiple
# commands.  Each produces a keyword argument of the same name in
# the decorated function.  "auto" sentinels are resolved at runtime
# by detect_platform() / detect_arch().

_VALID_PLATFORMS = [
    "auto",
    "any",
    "linux",
    "macos",
    "windows",
    "wasm",
    "wasm-mt",
    "wasi",
    "cosmo",
    "freebsd",
    "freebsd15",
    "openbsd",
    "netbsd",
    "haiku",
]
_VALID_ARCHES = [
    "auto",
    "x86_64",
    "arm64",
    "riscv64",
    "ppc64le",
    "ppc64",
    "s390x",
    "noarch",
    "wasm32",
]

_platform_opt = click.option(
    "--platform",
    type=click.Choice(_VALID_PLATFORMS, case_sensitive=False),
    default="auto",
    help="Target platform.  'auto' detects the current OS.",
)
_config_opt = click.option(
    "--config",
    type=click.Choice(["release", "debug"], case_sensitive=False),
    default="release",
    help="Build configuration (maps to CMAKE_BUILD_TYPE).",
)
_link_opt = click.option(
    "--link",
    type=click.Choice(["shared", "static"], case_sensitive=False),
    default="shared",
    help="Link mode -- shared (.so/.dylib/.dll) or static (.a/.lib).",
)
_prefix_opt = click.option(
    "--prefix",
    type=click.Path(),
    default="./deps",
    envvar="CVCPKG_PREFIX",
    help=(
        "Install prefix directory (will contain bin/, lib/, include/).  "
        "Set CVCPKG_PREFIX once instead of threading --prefix through a "
        "provisioning script whose prefix is not ./deps.  [env: CVCPKG_PREFIX]"
    ),
)
_keep_build_opt = click.option(
    "--keep-build-dir",
    is_flag=True,
    help="Keep intermediate build directories for debugging.",
)
_recipes_dir_opt = click.option(
    "--recipes-dir",
    "recipes_dirs",
    type=click.Path(exists=True),
    multiple=True,
    help=(
        "Extra recipes/ directory to overlay on top of the default "
        "(bundled) recipes.  May be specified multiple times; later "
        "directories win on name conflicts."
    ),
)
_no_default_recipes_opt = click.option(
    "--no-default-recipes",
    is_flag=True,
    default=False,
    help="Ignore the auto-detected default recipes directory;"
    " use only explicit --recipes-dir paths.",
)
_maintainer_opt = click.option(
    "--maintainer",
    type=str,
    default="",
    help="Override the maintainer field in the package manifest.",
)
_local_opt = click.option(
    "--local",
    "local_mode",
    is_flag=True,
    envvar="CVCPKG_LOCAL",
    help=(
        "Use local/bundled recipes only — do not contact a package server.  "
        "Without --local, cvcpkg connects to the server specified by "
        "CVCPKG_SERVER_URL (default: cvcpkg.org) to fetch the latest "
        "recipes and catalog.  [env: CVCPKG_LOCAL]"
    ),
)


def _bump_core_opts(f):  # type: ignore[no-untyped-def]
    """Attach the shared ``--bump`` family of options to a pack command.

    Produces the kwargs ``bump``, ``bump_write``, ``cvc_revision``,
    ``bump_scope``, ``server`` and ``token``.  ``--org`` is intentionally not
    included here because ``pack-all`` already defines its own; callers that
    need it add ``--org`` separately.
    """
    opts = [
        click.option(
            "--bump",
            is_flag=True,
            default=False,
            help="Auto-increment cvc_revision at pack time: query the server for "
            "the highest published +cvc.N and pack one above it (never below the "
            "recipe's committed revision).  recipe.yaml is not modified.",
        ),
        click.option(
            "--bump-write",
            is_flag=True,
            default=False,
            help="With --bump (or --cvc-revision), also write the resolved "
            "cvc_revision back into recipe.yaml so it can be committed.",
        ),
        click.option(
            "--cvc-revision",
            type=int,
            default=None,
            help="Pack at this exact cvc_revision (overrides the recipe).  "
            "Mutually exclusive with --bump; use it to pin a revision computed "
            "once by 'cvcpkg next-revision' across a build matrix.",
        ),
        click.option(
            "--bump-scope",
            type=click.Choice(["name", "variant"], case_sensitive=False),
            default="name",
            help="What counts as 'already published' when bumping: 'name' (default) "
            "considers every variant of the package so a family stays uniform "
            "across platforms/configs; 'variant' only the exact "
            "platform/arch/config/link tuple.",
        ),
        click.option(
            "--server",
            envvar="CVCPKG_SERVER_URL",
            default="",
            metavar="URL",
            help="Server queried by --bump (defaults to CVCPKG_SERVER_URL / "
            "cvcpkg.org).  [env: CVCPKG_SERVER_URL]",
        ),
        click.option(
            "--token",
            envvar="CVCPKG_TOKEN",
            default="",
            help="Bearer token for --bump queries against a private org.  " "[env: CVCPKG_TOKEN]",
        ),
    ]
    for opt in reversed(opts):
        f = opt(f)
    return f


def _resolve_recipes_dirs(
    extra: tuple[str, ...] = (),
    *,
    no_default: bool = False,
) -> list[Path]:
    """Return the canonical list of recipe directories.

    Unless *no_default* is ``True``, starts with the bundled/default
    recipes from ``find_recipes_dir()`` and appends any explicit ``extra``
    overlay directories.  Then, still unless *no_default*, appends the
    current working directory's ``./recipes`` when it holds at least one
    ``*/recipe.yaml`` and isn't already listed — so a one-shot
    ``cvcpkg build <name>`` from a repo root finds the repo-local recipe with
    no ``--recipes-dir``.  Later entries win on name conflicts, so this CWD
    overlay (added last) overrides a same-named bundled recipe.

    ``--no-default-recipes`` suppresses BOTH the bundled default and the CWD
    auto-overlay (they are both auto-detected); only explicit ``--recipes-dir``
    paths are then used.
    """
    from cvcpkg.builder import RecipeError, cwd_recipes_overlay, find_recipes_dir

    dirs: list[Path] = []
    if not no_default:
        try:
            dirs.append(find_recipes_dir())
        except RecipeError:
            pass
    for d in extra:
        p = Path(d).resolve()
        if p not in dirs:
            dirs.append(p)
    if not no_default:
        cwd_overlay = cwd_recipes_overlay(dirs)
        if cwd_overlay is not None:
            dirs.append(cwd_overlay)
    if not dirs:
        raise click.ClickException("could not find recipes directory")
    return dirs


def _validate_org_slug(ctx: click.Context, param: click.Parameter, value: str) -> str:
    """Click callback that validates --org using GitHub username rules."""
    if not value:
        return value
    from cvcpkg.orgs import validate_org_slug

    err = validate_org_slug(value)
    if err:
        raise click.BadParameter(err)
    return value


def _human_size(n: int) -> str:
    """Format bytes as a human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024.0:
            return f"{n:.1f} {unit}"
        n /= 1024.0  # type: ignore[assignment]
    return f"{n:.1f} PB"


def resolve_token(explicit: str, server_url: str) -> str:
    """The token to authenticate to *server_url* with, by precedence.

    ``--token`` (explicit) > ``CVCPKG_TOKEN`` env > a stored ``cvcpkg login``
    session for that server's host (auto-refreshed if the access token has
    expired).  A machine exporting ``CVCPKG_TOKEN`` therefore never consults the
    credential file and behaves exactly as before.
    """
    import os

    if explicit:
        return explicit
    env = os.environ.get("CVCPKG_TOKEN", "").strip()
    if env:
        return env
    try:
        from cvcpkg import credentials

        return credentials.token_for(credentials.host_of(server_url))
    except Exception:
        return ""


# `<name>-cp311` / `-cp312` / `-cp313` / `-cp313t`: one column per CPython
# recipe (tools/gen_python_recipes.py).  Script-less library columns declare no
# `provides: [<name>]`, so the bare name is no package at all.
_PYTHON_COLUMN = re.compile(r"-cp(\d+)(t?)$")


def _python_columns(
    name: str, entries: list[CatalogEntry], org: str | None
) -> dict[str, tuple[int, str]]:
    """``{column: (cpython version, "t" when free-threaded)}`` for *name* in *entries*.

    Only *org*'s columns count when *org* is set.
    """
    columns: dict[str, tuple[int, str]] = {}
    for e in entries:
        m = _PYTHON_COLUMN.search(e.name)
        if m and e.name[: m.start()] == name and not (org and e.org != org):
            columns[e.name] = (int(m.group(1)), m.group(2))
    return columns


def _python_column_hints(
    unresolved: list[ComponentReq],
    entries: list[CatalogEntry],
    requested_org: dict[str, str],
    installed: dict[str, str],
    *,
    command: str = "install",
) -> dict[str, str]:
    """``{name: hint}`` for each unresolved name with ``<name>-cpNN[t]`` columns.

    The hint lists the columns *entries* (this platform tuple) has and gives
    example ``cvcpkg <command>`` lines: the column of an interpreter already in
    the prefix, else of the newest one with the GIL, and the column of the
    interpreter the ``python3`` meta runs.  A name with no column is left out,
    so its error stays as it was.  ``install`` and ``download`` share it.
    """
    from cvcpkg.semver import version_sort_key

    python3 = [e for e in entries if e.name == "python3"]
    python3_runs = ""
    if python3:
        newest = max(python3, key=lambda e: version_sort_key(e.version))
        python3_runs = next(
            (d.name for d in newest.required_deps if re.fullmatch(r"python\d+t?", d.name)), ""
        )

    hints: dict[str, str] = {}
    for req in unresolved:
        columns = _python_columns(req.name, entries, requested_org.get(req.name))
        if not columns:
            continue
        order = sorted(columns, key=columns.__getitem__)
        interp = {col: f"python{v}{t}" for col, (v, t) in columns.items()}
        qual = f"{req.org}/" if req.org else ""
        in_prefix = [col for col in order if interp[col] in installed]
        if in_prefix:
            example = in_prefix[-1]
            why = f"{interp[example]} is already in this prefix"
        else:
            example = ([col for col in order if not columns[col][1]] or order)[-1]
            why = f"{command}s {interp[example]} with it"
        lines = [
            f"  {req.name} is a Python library, published once per interpreter as "
            f"{', '.join(order)}; no package is named {req.name} itself. "
            f"{command.capitalize()} the column for your interpreter, e.g.:",
            f"    cvcpkg {command} {qual}{example}{req.version}    ({why})",
        ]
        python3_col = next((col for col in order if interp[col] == python3_runs), "")
        if python3_col:
            lines.append(
                f"    cvcpkg {command} python3 {qual}{python3_col}{req.version}    "
                f"(for a bare python3, which runs {python3_runs})"
            )
        hints[req.name] = "\n".join(lines)
    return hints
