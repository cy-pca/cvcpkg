# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""CLI commands — auto-extracted from cli.py."""

from __future__ import annotations

from pathlib import Path

import click
import yaml

from cvcpkg._archive import safe_tar_extractall
from cvcpkg.cli import cli
from cvcpkg.cli._helpers import (
    _resolve_recipes_dirs,
)
from cvcpkg.optional import require_httpx

# ── Recipe distribution commands ────────────────────────────────


def _load_recipe_yaml(path: Path) -> dict:
    """*path* parsed as YAML.  libyaml's loader when PyYAML has it: pushing
    ~2,260 recipes spent 12 s of CPU in the pure-Python one, twice per recipe."""
    return yaml.load(path.read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))


def _vendored_members(recipe_path: Path, rdir: Path) -> list[tuple[Path, str]]:
    """``(path, arcname)`` of the vendored source tree a recipe with
    ``source.type: vendored`` bundles under ``_vendored/<path>/``, else none.

    The path is relative to the repo root (the parent of the recipes dir), as
    ``builder._resolve_vendored`` reads it.  A tree outside the repo, or one
    that holds the recipes dir itself (a recipe living in its own source
    tree), is not bundled: either would ship a whole checkout, and the server
    rejects the ``..`` member names the first one produces.  libcvc's recipes
    say ``path: ../../..``, which lands two levels above the libcvc repo, so
    every push of them failed with a 400.  They push without it.
    """
    recipe_yaml = recipe_path / "recipe.yaml"
    if not recipe_yaml.is_file():
        return []
    # push-all hashes every recipe, so skip the parse for the ~2,500 that
    # cannot say ``type: vendored``.
    text = recipe_yaml.read_text()
    if "vendored" not in text:
        return []
    data = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    source = data.get("source", {})
    if source.get("type") != "vendored" or not source.get("path"):
        return []
    repo_root = rdir.parent.resolve()
    vendored = (repo_root / source["path"]).resolve()
    if not vendored.is_dir():
        return []
    if not vendored.is_relative_to(repo_root) or rdir.resolve().is_relative_to(vendored):
        click.echo(
            f"cvcpkg: {recipe_path.name}: not bundling vendored source "
            f"{source['path']!r} ({vendored}): it is outside {repo_root} or "
            "contains the recipes directory",
            err=True,
        )
        return []
    rel = vendored.relative_to(repo_root).as_posix()
    return [
        (f, f"_vendored/{rel}/{f.relative_to(vendored).as_posix()}")
        for f in sorted(vendored.rglob("*"))
        if f.is_file()
    ]


def _bundle_vendored_source(tar, recipe_path: Path, rdir: Path) -> None:
    """Add the recipe's vendored source tree (see ``_vendored_members``) to *tar*."""
    for f, arcname in _vendored_members(recipe_path, rdir):
        tar.add(f, arcname=arcname)


def _common_members(rdir: Path) -> list[tuple[Path, str]]:
    """``(path, arcname)`` of the shared ``_common/`` files every bundle from
    *rdir* carries."""
    common_dir = rdir / "_common"
    if not common_dir.is_dir():
        return []
    return [
        (f, f"_common/{f.relative_to(common_dir).as_posix()}")
        for f in sorted(common_dir.rglob("*"))
        if f.is_file()
    ]


def _bundle_members(
    name: str,
    recipe_path: Path,
    rdir: Path,
    *,
    vendored: bool = True,
    common: list[tuple[Path, str]] | None = None,
) -> list[tuple[Path, str]]:
    """``(path, arcname)`` of every file in the bundle a recipe is pushed as,
    in bundle order: ``<name>/`` (recipe.yaml, scripts, patches), the shared
    ``_common/`` sibling and, if *vendored*, the recipe's vendored source.
    Files sit under ``<name>/`` so build scripts' relative
    ``${SCRIPT_DIR}/../_common/...`` references resolve after extraction.

    *common* is ``_common_members(rdir)`` when the caller already has it:
    walking ``_common/`` again for each of ~2,500 recipes made push-all's
    hashing pass take 18-30 s instead of 4 (pathlib's ``relative_to``)."""
    members = [
        (f, f"{name}/{f.relative_to(recipe_path).as_posix()}")
        for f in sorted(recipe_path.rglob("*"))
        if f.is_file()
    ]
    members += _common_members(rdir) if common is None else common
    if vendored:
        members += _vendored_members(recipe_path, rdir)
    return members


def _pack_members(members: list[tuple[Path, str]]):
    """*members* (from ``_bundle_members``) as a tar.gz in a BytesIO."""
    import io
    import tarfile

    buf = io.BytesIO()
    # Level 6, not tarfile's default 9: the same size on recipe text, 25% less CPU.
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tar:
        for f, arcname in members:
            tar.add(f, arcname=arcname)
    buf.seek(0)
    return buf


def _recipe_bundle(name: str, recipe_path: Path, rdir: Path, *, vendored: bool = True):
    """The tar.gz a recipe is pushed as (see ``_bundle_members``)."""
    return _pack_members(_bundle_members(name, recipe_path, rdir, vendored=vendored))


# Changed whenever what the hash covers changes, so no older hash can match.
_RECIPE_HASH_SCHEME = b"cvcpkg recipe bundle 1\n"


def _recipe_hash(members: list[tuple[Path, str]], cache: dict | None = None) -> str:
    """SHA-256 (hex) of a bundle's content: each member's name, executable bit
    and bytes (a symlink's target), in bundle order.

    The tar.gz itself would not do: it records mtimes and owners, so the same
    tree packs differently on every checkout.  This is what ``recipe push`` /
    ``push-all`` send as ``recipe_hash`` and what push-all compares with the
    server's copy.  *cache* maps a path to its member digest, so the
    ``_common/`` files every bundle carries are read once per run.
    """
    import hashlib
    import os

    h = hashlib.sha256(_RECIPE_HASH_SCHEME)
    for f, arcname in members:
        digest = cache.get(f) if cache is not None else None
        if digest is None:
            if f.is_symlink():
                digest = b"l" + os.fsencode(os.readlink(f)) + b"\0"
            else:
                kind = b"x" if f.stat().st_mode & 0o111 else b"f"
                digest = kind + hashlib.sha256(f.read_bytes()).digest()
            if cache is not None:
                cache[f] = digest
        h.update(arcname.encode("utf-8", "surrogateescape") + b"\0" + digest)
    return h.hexdigest()


def _server_recipe_hashes(client, base: str, headers: dict, org_slug: str) -> dict[str, str] | None:
    """``{name: recipe_hash}`` for the recipes the server holds in *org_slug*
    (``""`` is the base set), or None if it cannot say.

    ``GET /v1/recipes`` returns at most 1,000 rows a page, so the ~2,500
    recipes take three requests.  A recipe pushed without a hash (an older
    client, or ``recipe push`` before it sent one) lists ``""``, which matches
    nothing, so it is pushed again.
    """
    hashes: dict[str, str] = {}
    offset = 0
    try:
        while True:
            resp = client.get(
                f"{base}/v1/recipes",
                headers=headers,
                params={"org_slug": org_slug, "limit": 1000, "offset": offset},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"server returned {resp.status_code}: {_error_detail(resp)}")
            data = resp.json()
            batch = data["recipes"]
            for r in batch:
                if (r.get("org_slug") or "") == org_slug:
                    hashes[r["name"]] = r.get("recipe_hash") or ""
            offset += len(batch)
            if not batch or offset >= int(data.get("total", 0)):
                break
    except Exception as exc:
        click.echo(
            f"cvcpkg: could not read the server's recipe hashes ({exc}); pushing every recipe",
            err=True,
        )
        return None
    return hashes


def _error_detail(resp) -> str:
    """The server's ``detail`` for a failed response, else its body."""
    detail = resp.text
    try:
        detail = resp.json().get("detail", detail)
    except Exception:
        pass
    return detail


@cli.group("recipe")
def recipe_group() -> None:
    """Manage server-side recipe bundles."""


@recipe_group.command("sync-common")
@click.argument("recipes_dir", type=click.Path(exists=True, file_okay=False))
@click.option(
    "--dry-run",
    is_flag=True,
    help="Report what would change without writing anything.",
)
def recipe_sync_common(recipes_dir: str, dry_run: bool) -> None:
    """Refresh a recipes directory's shared ``_common/`` helpers.

    A local recipes tree (e.g. an air-gapped client work tree created by
    ``new-client-project.sh``) vendors a snapshot of ``recipes/_common`` at
    onboarding time.  Nothing refreshes it afterwards, yet it is what local
    builds source and what winhost stages to the Windows host -- so helpers
    added to cvcpkg later (e.g. ``stage-source.sh``) are silently missing and
    builds fail with confusing errors deep into a job.

    This copies the authoritative ``_common/`` from the installed cvcpkg into
    *RECIPES_DIR*.  Run it after upgrading cvcpkg.

    \b
    Example:
      cvcpkg recipe sync-common ~/clients/myproj/work/cvcpkg/recipes
    """
    import filecmp
    import shutil

    from cvcpkg.builder import find_recipes_dir

    try:
        src_common = find_recipes_dir() / "_common"
    except Exception as exc:  # pragma: no cover - defensive
        raise click.ClickException(f"could not locate cvcpkg's recipes: {exc}") from exc
    if not src_common.is_dir():
        raise click.ClickException(f"cvcpkg has no bundled _common at {src_common}")

    dst_common = Path(recipes_dir).resolve() / "_common"
    if dst_common.resolve() == src_common.resolve():
        click.echo("cvcpkg: source and destination are the same tree; nothing to do.")
        return

    added: list[str] = []
    updated: list[str] = []
    for src in sorted(p for p in src_common.rglob("*") if p.is_file()):
        rel = src.relative_to(src_common)
        dst = dst_common / rel
        if not dst.exists():
            added.append(str(rel))
        elif not filecmp.cmp(src, dst, shallow=False):
            updated.append(str(rel))
        else:
            continue
        if not dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    if not added and not updated:
        click.echo(f"cvcpkg: {dst_common} is already up to date.")
        return

    verb = "would add" if dry_run else "added"
    for rel in added:
        click.echo(f"  {verb}: {rel}")
    verb = "would update" if dry_run else "updated"
    for rel in updated:
        click.echo(f"  {verb}: {rel}")
    click.echo(
        f"cvcpkg: {'would sync' if dry_run else 'synced'} {len(added) + len(updated)} "
        f"file(s) into {dst_common} (from {src_common})"
    )


@recipe_group.command("push")
@click.argument("name")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    required=True,
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option(
    "--recipes-dir",
    "recipes_dirs",
    type=click.Path(exists=True),
    multiple=True,
    help="Extra recipes directory to overlay on the default.",
)
@click.option(
    "--no-default-recipes",
    is_flag=True,
    default=False,
    help="Ignore the auto-detected default recipes directory.",
)
@click.option("--org", "org_slug", default="", help="Organization scope.")
def recipe_push(
    name: str,
    server: str,
    token: str,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
    org_slug: str,
):
    """Bundle and push a recipe to the server."""
    httpx = require_httpx("publish")

    rdirs = _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes)

    # Search for the recipe in reverse order (later = higher priority)
    rdir = None
    for d in reversed(rdirs):
        if (d / name).is_dir() and (d / name / "recipe.yaml").is_file():
            rdir = d
            break
    if rdir is None:
        rdir = rdirs[0]

    recipe_path = rdir / name
    if not recipe_path.is_dir():
        raise click.ClickException(f"recipe directory not found: {recipe_path}")

    members = _bundle_members(name, recipe_path, rdir)
    buf = _pack_members(members)

    # Read recipe.yaml for version info
    recipe_yaml = recipe_path / "recipe.yaml"
    version = ""
    if recipe_yaml.is_file():
        import yaml

        with open(recipe_yaml) as f:
            data = yaml.safe_load(f)
        recipe_info = data.get("recipe", {})
        version = recipe_info.get("upstream_version", "")

    url = f"{server.rstrip('/')}/v1/recipes/{name}"
    # The hash lets a later push-all see that the server has this content.
    params = {"org_slug": org_slug, "version": version, "recipe_hash": _recipe_hash(members)}
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=60) as client:
        resp = client.post(
            url,
            headers=headers,
            params=params,
            files={"file": (f"{name}.tar.gz", buf, "application/gzip")},
        )
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        raise click.ClickException(f"server returned {resp.status_code}: {detail}")
    data = resp.json()
    click.echo(
        f"Recipe '{data['name']}' uploaded "
        f"(version={data.get('version', '')}, "
        f"size={data.get('bundle_size', 0)} bytes)"
    )


@recipe_group.command("list")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    required=True,
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option("--org", "org_slug", default=None, help="Filter by organization.")
def recipe_list(server: str, token: str, org_slug: str | None):
    """List recipes available on the server."""
    httpx = require_httpx()

    params: dict[str, str] = {}
    if org_slug is not None:
        params["org_slug"] = org_slug
    url = f"{server.rstrip('/')}/v1/recipes"
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=30) as client:
        resp = client.get(url, headers=headers, params=params)
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        raise click.ClickException(f"server returned {resp.status_code}: {detail}")
    data = resp.json()
    recipes = data.get("recipes", [])
    if not recipes:
        click.echo("No recipes found.")
        return
    click.echo(f"{'Name':<25} {'Version':<15} {'Size':>10}  {'Uploaded':>20}")
    click.echo("-" * 75)
    for r in recipes:
        size_str = f"{r.get('bundle_size', 0):,}"
        click.echo(
            f"{r['name']:<25} {r.get('version', ''):<15} "
            f"{size_str:>10}  {r.get('updated_at', 'unknown'):>20}"
        )


@recipe_group.command("delete")
@click.argument("name")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    required=True,
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option("--org", "org_slug", default="", help="Organization scope.")
def recipe_delete(name: str, server: str, token: str, org_slug: str):
    """Delete a recipe from the server (admin only)."""
    httpx = require_httpx()

    url = f"{server.rstrip('/')}/v1/recipes/{name}"
    params = {"org_slug": org_slug}
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=30) as client:
        resp = client.delete(url, headers=headers, params=params)
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        raise click.ClickException(f"server returned {resp.status_code}: {detail}")
    click.echo(f"Recipe '{name}' deleted.")


@recipe_group.command("publish")
@click.argument("name")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    required=True,
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option(
    "--recipes-dir",
    "recipes_dirs",
    type=click.Path(exists=True),
    multiple=True,
    help="Extra recipes directory to overlay on the default.",
)
@click.option(
    "--no-default-recipes",
    is_flag=True,
    default=False,
    help="Ignore the auto-detected default recipes directory.",
)
@click.option("--org", "org_slug", default="", help="Organization scope.")
def recipe_publish(
    name: str,
    server: str,
    token: str,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
    org_slug: str,
):
    """Publish a recipe to the server (push recipe + register placeholder package).

    This pushes the recipe bundle to the server and registers a
    placeholder entry in the catalog so the recipe is discoverable.
    The placeholder has no build artifacts — it signals that the recipe
    is available for remote builds or local source builds.

    \b
    Examples:
      cvcpkg recipe publish zlib
      cvcpkg recipe publish my-library --org my-org
    """
    httpx = require_httpx("publish")

    base = server.rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}

    rdirs = _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes)

    # Search for the recipe in reverse order (later = higher priority)
    rdir = None
    for d in reversed(rdirs):
        if (d / name).is_dir() and (d / name / "recipe.yaml").is_file():
            rdir = d
            break
    if rdir is None:
        rdir = rdirs[0]

    recipe_path = rdir / name
    if not recipe_path.is_dir():
        raise click.ClickException(f"recipe directory not found: {recipe_path}")

    # Read recipe metadata
    recipe_yaml = recipe_path / "recipe.yaml"
    version = ""
    description = ""
    homepage = ""
    pkg_license = ""
    maintainer_field = ""
    if recipe_yaml.is_file():
        recipe_data = yaml.safe_load(recipe_yaml.read_text())
        recipe_info = recipe_data.get("recipe", {})
        version = recipe_info.get("upstream_version", "")
        cvc_rev = recipe_data.get("cvc_revision", recipe_info.get("cvc_revision", 1))
        full_version = f"{version}+cvc.{cvc_rev}" if version else ""
        description = recipe_info.get("description", "")
        homepage = recipe_info.get("homepage", "")
        pkg_license = recipe_info.get("license", "")
        maintainer_field = recipe_info.get("maintainer", "")
    else:
        full_version = ""

    # 1. Push the recipe bundle (reuse recipe push logic)
    members = _bundle_members(name, recipe_path, rdir, vendored=False)
    buf = _pack_members(members)

    url = f"{base}/v1/recipes/{name}"
    params = {"org_slug": org_slug, "version": version, "recipe_hash": _recipe_hash(members)}
    with httpx.Client(timeout=60) as client:
        resp = client.post(
            url,
            headers=headers,
            params=params,
            files={"file": (f"{name}.tar.gz", buf, "application/gzip")},
        )
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        raise click.ClickException(f"recipe push failed ({resp.status_code}): {detail}")
    click.echo(f"Recipe '{name}' pushed (version={version})")

    # 2. Register placeholder package entry via POST /v1/recipes/{name}/register
    with httpx.Client(timeout=30) as client:
        resp = client.post(
            f"{base}/v1/recipes/{name}/register",
            headers=headers,
            json={
                "version": full_version,
                "description": description,
                "homepage": homepage,
                "license": pkg_license,
                "maintainer": maintainer_field,
                "org_slug": org_slug,
            },
        )
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        click.echo(f"cvcpkg: warning: placeholder registration failed: {detail}", err=True)
    else:
        click.echo(f"Recipe '{name}' registered in catalog (version={full_version})")


@recipe_group.command("pull")
@click.argument("name")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    default="",
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option("--org", "org_slug", default="", help="Organization scope.")
@click.option(
    "--output-dir",
    type=click.Path(),
    default="./recipes",
    help="Directory to extract the recipe into.",
)
def recipe_pull(name: str, server: str, token: str, org_slug: str, output_dir: str):
    """Download a recipe from the server.

    Downloads the recipe bundle and extracts it to --output-dir/<name>/.
    This lets you inspect or locally build a recipe from the server.

    \b
    Examples:
      cvcpkg recipe pull zlib
      cvcpkg recipe pull zlib --output-dir ./my-recipes
    """
    import tarfile

    httpx = require_httpx()

    base = server.rstrip("/")
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params: dict[str, str] = {}
    if org_slug:
        params["org_slug"] = org_slug

    with httpx.Client(timeout=120) as client:
        resp = client.get(f"{base}/v1/recipes/{name}", headers=headers, params=params)
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        raise click.ClickException(f"failed to download recipe '{name}': {detail}")

    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    bundle_path = output / f"{name}.tar.gz"
    bundle_path.write_bytes(resp.content)

    with tarfile.open(bundle_path, "r:gz") as tar:
        safe_tar_extractall(tar, output)
    bundle_path.unlink()
    click.echo(f"Recipe '{name}' extracted to {output / name}")


@recipe_group.command("pull-all")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    default="",
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option("--org", "org_slug", default="", help="Organization scope (empty = base set).")
@click.option(
    "--output-dir",
    type=click.Path(),
    default="./recipes",
    help="Directory to extract recipes into.",
)
def recipe_pull_all(server: str, token: str, org_slug: str, output_dir: str):
    """Download the full recipe set from the server.

    Downloads all recipes as a single bundle and extracts them to
    --output-dir.  Use --org to download an organization's recipe set
    instead of the base set.

    \b
    Examples:
      cvcpkg recipe pull-all
      cvcpkg recipe pull-all --org my-org --output-dir ./org-recipes
    """
    import tarfile

    httpx = require_httpx()

    base = server.rstrip("/")
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params: dict[str, str] = {}
    if org_slug:
        params["org_slug"] = org_slug

    click.echo(f"cvcpkg: downloading recipe set from {base} ...")
    with httpx.Client(timeout=300) as client:
        resp = client.get(f"{base}/v1/recipes/bundle", headers=headers, params=params)
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        raise click.ClickException(f"failed to download recipe set: {detail}")

    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    bundle_path = output / "recipes-bundle.tar.gz"
    bundle_path.write_bytes(resp.content)

    with tarfile.open(bundle_path, "r:gz") as tar:
        safe_tar_extractall(tar, output)
    bundle_path.unlink()

    # Count extracted recipes
    recipe_count = sum(1 for d in output.iterdir() if d.is_dir() and (d / "recipe.yaml").is_file())
    click.echo(f"cvcpkg: {recipe_count} recipes extracted to {output}")


@recipe_group.command("push-all")
@click.option(
    "--server",
    envvar="CVCPKG_SERVER_URL",
    required=True,
    metavar="URL",
    help="cvcpkg-server URL.  [env: CVCPKG_SERVER_URL]",
)
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    required=True,
    help="Bearer token.  [env: CVCPKG_TOKEN]",
)
@click.option(
    "--recipes-dir",
    "recipes_dirs",
    type=click.Path(exists=True),
    multiple=True,
    help="Extra recipes directory to overlay on the default.",
)
@click.option(
    "--no-default-recipes",
    is_flag=True,
    default=False,
    help="Ignore the auto-detected default recipes directory.",
)
@click.option("--org", "org_slug", default="", help="Organization scope.")
@click.option(
    "--only",
    "only",
    multiple=True,
    metavar="NAME",
    help="Push just this recipe (repeatable) instead of every one.",
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Push every recipe, even one whose content the server already has.",
)
@click.option(
    "--jobs",
    "-j",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="Recipes to upload at once.",
)
def recipe_push_all(
    server: str,
    token: str,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
    org_slug: str,
    only: tuple[str, ...],
    force: bool,
    jobs: int,
):
    """Push all recipes from the default + overlay directories to the server.

    Iterates every recipe in the bundled recipes directory (and any
    extra ``--recipes-dir`` overlays) and pushes each one to the
    server.  Later directories win on name conflicts.  ``--only`` limits
    the push to the named recipes; one that no directory has is an error
    and nothing is pushed.

    A recipe whose content hash matches the one the server stores for it
    is left alone, so a run pushes only what changed since the last push.
    ``--force`` pushes every recipe regardless.  ``--jobs`` uploads that
    many at once.

    \b
    Examples:
      cvcpkg recipe push-all
      cvcpkg recipe push-all --recipes-dir ./my-extra-recipes
      cvcpkg recipe push-all --only zlib --only openssl
    """
    from concurrent.futures import ThreadPoolExecutor

    httpx = require_httpx("publish")

    base = server.rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}

    rdirs = _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes)

    # Merge recipes from all dirs (later dirs win on name conflicts).
    # For each recipe we track which rdir it came from so we can
    # bundle the correct _common/ sibling.
    recipe_map: dict[str, tuple[Path, Path]] = {}  # name -> (recipe_path, rdir)
    for rdir in rdirs:
        if not rdir.is_dir():
            continue
        for recipe_path in sorted(rdir.iterdir()):
            if not recipe_path.is_dir() or recipe_path.name.startswith(("_", ".")):
                continue
            if not (recipe_path / "recipe.yaml").is_file():
                continue
            recipe_map[recipe_path.name] = (recipe_path, rdir)

    if only:
        missing = sorted(set(only) - set(recipe_map))
        if missing:
            raise click.ClickException(f"no such recipe: {', '.join(missing)}")
        names = sorted(set(only))
    else:
        names = sorted(recipe_map)

    # Hash what each bundle would hold.  That costs a read of each recipe's
    # files (``_common/`` once), where packing one costs 41 ms of gzip; only
    # the recipes the server lacks are packed.
    digests: dict = {}
    commons: dict[Path, list[tuple[Path, str]]] = {}
    todo = []  # (name, recipe_path, members, recipe_hash)
    for name in names:
        recipe_path, rdir = recipe_map[name]
        if rdir not in commons:
            commons[rdir] = _common_members(rdir)
        members = _bundle_members(name, recipe_path, rdir, common=commons[rdir])
        todo.append((name, recipe_path, members, _recipe_hash(members, digests)))

    def _push(item):
        name, recipe_path, members, recipe_hash = item
        version = ""
        try:
            recipe_info = _load_recipe_yaml(recipe_path / "recipe.yaml").get("recipe", {})
            version = recipe_info.get("upstream_version", "")
            params = {"org_slug": org_slug, "version": version, "recipe_hash": recipe_hash}
            resp = client.post(
                f"{base}/v1/recipes/{name}",
                headers=headers,
                params=params,
                files={"file": (f"{name}.tar.gz", _pack_members(members), "application/gzip")},
            )
        except Exception as exc:
            return name, version, None, exc
        return name, version, resp, None

    pushed = 0
    failed = 0
    unchanged = None
    # One client for the whole run.  A client per recipe built a TLS context
    # (33 ms of CPU) and opened a new connection (a TCP and TLS handshake)
    # 2,260 times.  The upload threads share it (and its connection pool).
    with httpx.Client(timeout=60) as client:
        # Pushing all ~2,500 recipes took populate-server 13-32 min for one
        # changed recipe: a request each, ~126 KiB each (``_common/`` rides in
        # every bundle), one after another.  The server stores the hash each
        # push sends, so three listing requests say which ones it already has.
        stored = None if force else _server_recipe_hashes(client, base, headers, org_slug)
        if stored is not None:
            before = len(todo)
            todo = [t for t in todo if stored.get(t[0]) != t[3]]
            unchanged = before - len(todo)
            click.echo(f"cvcpkg: {len(todo)} of {before} recipes differ from the server's copy")
        # map() yields in submission order, so the log stays sorted by name.
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for name, version, resp, exc in pool.map(_push, todo):
                if exc is not None:
                    click.echo(f"  {name}: error ({exc})", err=True)
                    failed += 1
                elif resp.status_code >= 400:
                    click.echo(
                        f"  {name}: failed ({resp.status_code}): {_error_detail(resp)}", err=True
                    )
                    failed += 1
                else:
                    click.echo(f"  {name} (version={version})")
                    pushed += 1

    summary = f"cvcpkg: pushed {pushed} recipes ({failed} failed)"
    if unchanged is not None:
        summary += f", {unchanged} unchanged on the server"
    click.echo(summary)
    # Every push failing is a broken setup, not one bad recipe: fail the step
    # so CI shows it.  libcvc's publish job printed "pushed 0 recipes (17
    # failed)" and passed.  A partial failure stays exit 0 so a
    # populate run over the whole recipe set still goes on to build.
    if failed and not pushed:
        raise click.ClickException(f"no recipe was pushed ({failed} failed)")
