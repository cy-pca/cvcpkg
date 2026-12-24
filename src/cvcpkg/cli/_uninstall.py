# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""The ``cvcpkg uninstall`` command."""

from __future__ import annotations

from pathlib import Path

import click

from cvcpkg.cli import cli
from cvcpkg.cli._helpers import _prefix_opt, _resolve_recipes_dirs


def _lifecycle_plans(prefix_path: Path, names: list[str]) -> list:
    """(Lifecycle, recorded values) for each package with recorded lifecycle
    state, after printing each one's ``plan`` hook output as its damage report.
    """
    from cvcpkg.lifecycle import LifecycleError, load_lifecycle, read_state, run_script

    hooked = []
    for name in names:
        state = read_state(prefix_path, name)
        if state is None:
            continue
        try:
            lc = load_lifecycle(prefix_path, name)
        except LifecycleError as exc:
            raise click.ClickException(str(exc)) from exc
        if lc is None:
            continue
        values = {str(k): str(v) for k, v in (state.get("params") or {}).items()}
        click.echo(
            f"cvcpkg: {name} made changes outside the prefix ("
            + ", ".join(f"{k}={v}" for k, v in values.items())
            + f"; state: {state.get('status', '?')})."
        )
        if lc.plan is not None:
            proc = run_script(prefix_path, lc, "plan", values, capture=True)
            for line in (proc.stdout or "").splitlines():
                click.echo(f"    {line}")
            if proc.returncode != 0:
                raise click.ClickException(
                    f"{name}'s plan hook exited {proc.returncode}, so what its teardown "
                    f"would destroy is unknown; nothing removed.\n{(proc.stderr or '').strip()}"
                )
        elif lc.uninstall is not None:
            click.echo("    (its recipe gives no plan of what its uninstall hook removes)")
        hooked.append((lc, values))
    return hooked


# ── uninstall ───────────────────────────────────────────────────


@cli.command()
@click.argument("components", nargs=-1, required=True)
@_prefix_opt
@click.option(
    "--cascade",
    is_flag=True,
    help=(
        "Also uninstall every installed package that (transitively) depends "
        "on a target.  Without this flag, uninstall refuses when dependents "
        "exist rather than silently breaking them."
    ),
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be removed without touching the prefix.",
)
@click.option(
    "-y",
    "--yes",
    is_flag=True,
    help=(
        "Do not ask before removing.  On a terminal, uninstall shows what it "
        "will remove and asks first; without a terminal it refuses to run a "
        "package's teardown (its lifecycle uninstall hook) unless --yes is given."
    ),
)
def uninstall(
    components: tuple[str, ...], prefix: str, cascade: bool, dry_run: bool, yes: bool
) -> None:
    """Uninstall component bundles from a prefix.

    Removes the files each named component's bundle extracted into the
    prefix, prunes directories the removal emptied, and rewrites the
    lockfile.  When other installed packages depend on a target, the
    command refuses to proceed; pass --cascade to remove the dependent
    closure along with it.

    File lists are read from the bundle archives recorded in the lockfile
    (served from the local download cache, re-downloaded if evicted).  A
    component that was built from source has no archive, so it cannot be
    uninstalled this way — recreate the prefix without it instead.

    A package whose recipe declares a ``lifecycle:`` block (see
    cvcpkg.lifecycle) also made changes outside the prefix when it was
    installed.  Its ``plan`` hook reports what tearing those down destroys,
    uninstall shows that report, and its ``uninstall`` hook runs, with the
    parameters recorded at install, before any file is removed.  A failed
    hook leaves the package installed so the command can be re-run.

    \b
    Examples:
      cvcpkg uninstall python313 --prefix ./deps
      cvcpkg uninstall boost --cascade --prefix ./deps
      cvcpkg uninstall zlib --dry-run --prefix ./deps
      cvcpkg uninstall netbox-vm --yes --prefix ./ops
    """
    from cvcpkg.cache import default_cache_dir
    from cvcpkg.lockfile import Lockfile
    from cvcpkg.uninstaller import (
        dependent_closure,
        execute_removal,
        fetch_removal_archive,
        load_installed,
        plan_removal,
    )

    prefix_path = Path(prefix).resolve()
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    if not lock_path.is_file():
        raise click.ClickException(f"no lockfile at {lock_path} -- nothing to uninstall.")
    lock = Lockfile.read(lock_path)

    targets = list(dict.fromkeys(components))  # dedupe, keep order
    installed_names = {b.name for b in lock.bundles}
    missing = [t for t in targets if t not in installed_names]
    if missing:
        listing = ", ".join(sorted(installed_names)) or "(none)"
        raise click.ClickException(
            f"not installed in {prefix_path}: {', '.join(missing)}.\n"
            f"The lockfile lists: {listing}."
        )

    # Local recipes are only a fallback dep source for source-built entries;
    # like install's conflict check, their absence must not fail the command.
    try:
        rdirs: list[Path] | None = _resolve_recipes_dirs((), no_default=False)
    except click.ClickException:
        rdirs = None

    cache_dir = default_cache_dir()
    packages = load_installed(lock, cache_dir, rdirs)

    # A bystander with unknown deps could invisibly depend on a target; warn
    # rather than refuse -- the archive may simply have been evicted, and
    # refusing would make such prefixes permanently un-uninstallable.  One
    # summary line, not one per package: a prefix that has been around a while
    # can easily have a dozen bundles aged out of the cache.
    unknown = [n for n, p in sorted(packages.items()) if not p.deps_known and n not in targets]
    if unknown:
        click.echo(
            f"cvcpkg: warning -- cannot determine the dependencies of "
            f"{len(unknown)} installed package(s), so they are treated as "
            f"depending on nothing (no cached archive and no local recipe): "
            f"{', '.join(unknown)}",
            err=True,
        )

    closure = dependent_closure(set(targets), packages)
    dependents = sorted(closure - set(targets))
    if dependents and not cascade:
        raise click.ClickException(
            f"cannot uninstall {', '.join(targets)}: "
            f"other installed package(s) depend on the target(s): {', '.join(dependents)}.\n"
            f"Uninstalling would break them.  Either uninstall the dependents first, or\n"
            f"re-run with --cascade to uninstall the whole dependent closure:\n"
            f"  cvcpkg uninstall {' '.join(targets)} --cascade --prefix {prefix_path}"
        )

    removal_names = sorted(closure) if cascade else list(targets)
    removal = {n: packages[n] for n in removal_names}
    kept = {n: p for n, p in packages.items() if n not in removal}

    # Removal targets hard-require their archive: it is the file list.
    for name, pkg in removal.items():
        if pkg.source_built:
            raise click.ClickException(
                f"{name!r} was built from source; no archive records its files, so "
                f"cvcpkg cannot remove it file-by-file.\n"
                f"Recreate the prefix without it instead, e.g.:\n"
                f"  cvcpkg install <remaining components> --prefix <new-dir>"
            )
        if pkg.archive is None:
            click.echo(f"cvcpkg: fetching archive for {name} {pkg.entry.version} ...")
            fetch_removal_archive(pkg, lock, cache_dir)

    plan = plan_removal(removal, kept, lock.platform)

    verb = "would uninstall" if dry_run else "uninstalling"
    click.echo(f"cvcpkg: {verb} {len(removal)} package(s) from {prefix_path}:")
    for name in removal_names:
        tag = "  [dependent]" if name not in targets else ""
        click.echo(
            f"  {name} == {removal[name].entry.version} ({len(plan.remove[name])} file(s)){tag}"
        )
    if plan.shared_kept:
        click.echo(
            f"cvcpkg: keeping {len(plan.shared_kept)} path(s) also owned by remaining packages."
        )
    hooked = _lifecycle_plans(prefix_path, removal_names)
    if dry_run:
        click.echo("cvcpkg: dry run -- nothing removed.")
        return

    import sys

    if not yes:
        if sys.stdin.isatty():
            if not click.confirm("cvcpkg: proceed with the removal above?", default=False):
                raise click.ClickException("not confirmed -- nothing removed.")
        elif hooked:
            raise click.ClickException(
                f"{', '.join(lc.package for lc, _ in hooked)} will tear down what "
                f"it created outside the prefix (above), and there is no terminal "
                f"to confirm on.  Re-run with --yes to go ahead."
            )

    from cvcpkg.lifecycle import run_script, state_path, write_state

    # Teardown first, in reverse of the removal order, stopping at the first failure:
    # the files (the hook scripts among them) stay, so a re-run can retry.
    for lc, values in reversed(hooked):
        if lc.uninstall is None:
            continue
        click.echo(f"cvcpkg: running {lc.package}'s uninstall hook ...")
        proc = run_script(prefix_path, lc, "uninstall", values)
        if proc.returncode != 0:
            write_state(prefix_path, lc.package, values, "uninstall-failed")
            raise click.ClickException(
                f"{lc.package}'s uninstall hook exited {proc.returncode}; nothing was removed "
                f"from the prefix.  Fix the cause and re-run the uninstall."
            )
    for lc, _values in hooked:
        state_path(prefix_path, lc.package).unlink(missing_ok=True)

    all_paths = [p for name in removal_names for p in plan.remove[name]]
    result = execute_removal(prefix_path, all_paths)

    # Rewrite the lockfile even when some paths could not be removed: the
    # packages ARE gone as far as the prefix is concerned, and leaving them
    # listed would make a re-run try to remove them all over again.
    lock.bundles = [b for b in lock.bundles if b.name not in removal]
    lock.write(lock_path)

    summary = f"cvcpkg: done -- removed {result.removed} file(s)"
    if result.absent:
        summary += f" ({result.absent} already absent)"
    if result.dirs_pruned:
        summary += f", pruned {result.dirs_pruned} empty dir(s)"
    click.echo(summary)
    click.echo(f"cvcpkg: lockfile updated ({len(lock.bundles)} bundle(s) remain).")

    if result.failed:
        click.echo(
            f"cvcpkg: warning -- {len(result.failed)} path(s) could not be removed "
            f"and are still in the prefix:",
            err=True,
        )
        for path, reason in result.failed:
            click.echo(f"  {path}: {reason}", err=True)
