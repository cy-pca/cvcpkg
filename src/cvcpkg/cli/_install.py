# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""CLI commands — auto-extracted from cli.py."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import click

from cvcpkg.cli import cli
from cvcpkg.cli._catalog import _fetch_mirror_urls
from cvcpkg.cli._helpers import (
    _VALID_ARCHES,
    _config_opt,
    _link_opt,
    _local_opt,
    _no_default_recipes_opt,
    _platform_opt,
    _prefix_opt,
    _recipes_dir_opt,
    _resolve_recipes_dirs,
    _validate_org_slug,
)

if TYPE_CHECKING:
    from cvcpkg.lockfile import LockEntry, Lockfile
    from cvcpkg.manifest import CatalogEntry, ComponentReq
    from cvcpkg.uninstaller import InstalledPackage

# A recipe with `license_acceptance:` is built only once the user accepts its
# vendor's terms (see cvcpkg.installer.require_license_acceptance).
_accept_license_opt = click.option(
    "--accept-license",
    "accept_licenses",
    multiple=True,
    metavar="NAME",
    help=(
        "Accept the vendor license of component NAME (repeatable).  A recipe "
        "with license_acceptance (e.g. msvc) is built only after you accept its "
        "terms: on a terminal cvcpkg asks; otherwise pass this flag or set the "
        "recipe's CVCPKG_ACCEPT_<NAME>_LICENSE=1."
    ),
)

# ── install ─────────────────────────────────────────────────────


@cli.command()
@click.argument("components", nargs=-1)
@click.option(
    "--from",
    "from_file",
    type=click.Path(exists=True),
    help="Path to a cvc-requirements.yaml file listing components to install.",
)
@_prefix_opt
@click.option(
    "--release",
    metavar="VER",
    help="Pin to a specific libcvc-deps release version (e.g. 1.2.0).",
)
@_platform_opt
@click.option(
    "--arch",
    type=click.Choice(_VALID_ARCHES, case_sensitive=False),
    default="auto",
    help="Target architecture.  'auto' detects the current CPU.",
)
@_config_opt
@_link_opt
@click.option(
    "--token",
    envvar="CVCPKG_TOKEN",
    default=None,
    help="Bearer token for installing packages from a private org (catalog "
    "resolution + archive download). Only sent to the configured server/root "
    "origin.  [env: CVCPKG_TOKEN]",
)
@click.option(
    "--org",
    default="",
    callback=_validate_org_slug,
    help="Default organization slug to scope resolution for every requested "
    "component that is not already org-qualified as 'org/name' (e.g. "
    "--org utdbg is equivalent to prefixing each name with 'utdbg/'). "
    "Private orgs still require --token / CVCPKG_TOKEN.",
)
@click.option(
    "--catalog",
    metavar="URL",
    help="Override catalog URL or path to a local catalog YAML file.",
)
@click.option(
    "--catalog-revision",
    type=int,
    metavar="REV",
    help="Pin to a specific catalog revision number.",
)
@click.option(
    "--source",
    type=click.Choice(["auto", "server", "github"], case_sensitive=False),
    default="auto",
    help=(
        "Catalog source strategy.  'server' uses cvcpkg.org only; "
        "'github' uses GitHub Pages/Releases only; 'auto' tries "
        "server first then falls back to GitHub (default)."
    ),
)
@click.option(
    "--ignore-abi",
    is_flag=True,
    help="Skip ABI compatibility checks (C++ standard, runtime, etc.).",
)
@click.option(
    "--verify-signatures/--no-verify-signatures",
    default=False,
    help="Verify Ed25519 signatures on downloaded archives when present.",
)
@click.option(
    "--require-signatures",
    is_flag=True,
    default=False,
    help="Require a valid Ed25519 signature on every archive; fail on any "
    "unsigned or invalidly-signed package.  Implies --verify-signatures.",
)
@click.option(
    "--fallback-to-source/--no-fallback-to-source",
    default=False,
    help="Build from source recipe when no prebuilt binary is available.",
)
@click.option(
    "--with-deps/--no-deps",
    default=True,
    help=(
        "The default --with-deps also installs each component's runtime "
        "dependencies, resolved from the catalog.  --no-deps installs only the "
        "named prebuilt bundle(s), from the command line or --from, and lists the "
        "dependencies it leaves out: for deps already in --prefix, provided some "
        "other way, or not needed where the bundle runs.  It cannot build from "
        "source (--local, --fallback-to-source): a source build needs its deps."
    ),
)
@_accept_license_opt
@_recipes_dir_opt
@_no_default_recipes_opt
@_local_opt
@click.option(
    "--keep-build-prefix/--strip-build-prefix",
    default=False,
    help=(
        "Keep any build prefix recorded for this deliverable instead of "
        "stripping it.  When a build separated the build-dependency closure "
        "(host tools, cross-toolchains, staged source packages) into its own "
        "prefix, install strips it by default -- it is a build-time byproduct. "
        "Pass --keep-build-prefix to retain it, e.g. to ship the sources."
    ),
)
@click.option(
    "--keep-host-tools/--strip-host-tools",
    default=None,
    hidden=True,
    help="Deprecated alias for --keep-build-prefix/--strip-build-prefix.",
)
@click.option(
    "--trust-mirror/--no-trust-mirror",
    default=None,
    help=(
        "Accept a mirror's ruling over its upstream's. By default upstream "
        "is authoritative, so a bundle the upstream retired is skipped even "
        "if this mirror still serves it. --no-trust-mirror restores that "
        "default when CVCPKG_TRUST_MIRROR is set in the environment."
    ),
)
@click.option(
    "--build-tool",
    "build_tools",
    multiple=True,
    hidden=True,
    help=(
        "A requested component that a build runs but never links (install-deps "
        "passes its recipe's build tools).  When this config/link has no bundle "
        "of it, install the nearest variant published for this platform/arch."
    ),
)
@click.option(
    "--param",
    "params",
    multiple=True,
    metavar="[PKG:]KEY=VALUE",
    help=(
        "Set a lifecycle parameter of a package whose recipe declares "
        "`lifecycle.params` (repeatable).  PKG: scopes it to one package.  "
        "The values are recorded in the prefix; uninstall passes the same "
        "values to the package's teardown."
    ),
)
@click.option(
    "--constraint",
    "constraints",
    type=(str, str),
    multiple=True,
    hidden=True,
    metavar="NAME SPEC",
    help=(
        "A version constraint on a requested component, in the resolver's syntax "
        "(==1.2.3+cvc.1, >=1.2,<2, ^3.0); a component spec can only say ==. "
        "install-deps passes its recipe's depends version: pins this way."
    ),
)
def install(
    components: tuple[str, ...],
    from_file: str | None,
    prefix: str,
    release: str | None,
    platform: str,
    arch: str,
    config: str,
    link: str,
    token: str | None,
    org: str,
    catalog: str | None,
    catalog_revision: int | None,
    source: str,
    ignore_abi: bool,
    verify_signatures: bool,
    require_signatures: bool,
    fallback_to_source: bool,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
    local_mode: bool,
    keep_build_prefix: bool,
    keep_host_tools: bool | None,
    trust_mirror: bool | None,
    accept_licenses: tuple[str, ...] = (),
    build_tools: tuple[str, ...] = (),
    with_deps: bool = True,
    constraints: tuple[tuple[str, str], ...] = (),
    params: tuple[str, ...] = (),
) -> None:
    """Install component bundles into a prefix.

    Downloads and extracts prebuilt component archives from the
    libcvc-deps release catalog.  Components can be specified as
    positional arguments or loaded from a cvc-requirements.yaml
    file via --from.

    Use --local to skip the catalog and build everything from local
    recipes (implies --fallback-to-source).

    \b
    Examples:
      # Install from a requirements file
      cvcpkg install --from cvc-requirements.yaml --prefix ./deps

      # Override config for a debug build (file says release)
      cvcpkg install --from cvc-requirements.yaml --config debug

      # Install individual components by name
      cvcpkg install zlib boost --prefix ./deps

      # Build from local recipes only (no server)
      cvcpkg install --local zlib boost --prefix ./deps

      # Pin a specific component version
      cvcpkg install zlib==1.3.1+cvc.1 --prefix ./deps

      # Just this bundle, without its runtime deps
      cvcpkg install arigl-web --platform wasm --no-deps --prefix ./site

    When using --from, the CLI flags --platform, --arch, --config,
    and --link override the corresponding values in the requirements
    file if explicitly provided on the command line.
    """
    from cvcpkg.builder import _detect_arch_for_platform
    from cvcpkg.cache import default_cache_dir
    from cvcpkg.catalog import (
        catalog_entries,
        fetch_catalog,
        load_catalog_from_file,
        newer_revision_available,
    )
    from cvcpkg.errors import InstallError, IntegrityError, ResolveError, SchemaError
    from cvcpkg.installer import (
        build_from_source_fallback,
        install_entry,
        license_gated_components,
        not_redistributable_deps,
        require_license_acceptance,
        source_build_deps,
    )
    from cvcpkg.lockfile import LockEntry, Lockfile
    from cvcpkg.manifest import Requirements, parse_component_spec
    from cvcpkg.platform import detect_platform, is_static_only_platform

    ctx = click.get_current_context()
    prefix_path = Path(prefix).resolve()

    # An explicit --token reaches the origin-scoped auth on the catalog fetch
    # and archive download (cvcpkg.config.server_auth_headers) via the
    # environment, the same channel CVCPKG_TOKEN already uses. Setting it when
    # the env var already carries it is a harmless no-op.
    if token:
        # Restore the environment when this invocation ends: os.environ is
        # process-wide and cvcpkg is not always a process (it is imported by
        # the server, by tests, and by anything embedding the CLI), so an
        # un-popped token becomes the standing credential for everything that
        # runs after it in the same interpreter.  Same leak shape as #497.
        # Only pop if we actually introduced the key -- a value already in the
        # environment is left exactly as it was.
        _had_token = "CVCPKG_TOKEN" in os.environ
        _prev_token = os.environ.get("CVCPKG_TOKEN")
        os.environ["CVCPKG_TOKEN"] = token

        def _restore_token() -> None:
            if _had_token:
                os.environ["CVCPKG_TOKEN"] = _prev_token or ""
            else:
                os.environ.pop("CVCPKG_TOKEN", None)

        ctx.call_on_close(_restore_token)

    if keep_host_tools is not None:
        click.echo(
            "cvcpkg: warning — --keep-host-tools/--strip-host-tools is deprecated; use "
            "--keep-build-prefix/--strip-build-prefix (the prefix now also holds "
            "staged source packages).",
            err=True,
        )
        keep_build_prefix = keep_host_tools

    # --local implies --fallback-to-source and skips the catalog entirely
    if local_mode:
        fallback_to_source = True
        skip_catalog = True
    else:
        skip_catalog = False

    # --no-deps installs prebuilt bundles only.  A source build needs its build
    # and runtime deps in the prefix, which is what --no-deps leaves out.
    if not with_deps and fallback_to_source:
        raise click.UsageError(
            "--no-deps installs prebuilt bundles only; it cannot be combined with "
            "--local or --fallback-to-source (a source build needs its deps)."
        )

    # ── Load or build the Requirements object ──
    #
    # Either parse a cvc-requirements.yaml file (--from) or construct
    # one from positional COMPONENTS arguments + CLI flags.
    if from_file:
        reqs = Requirements.from_yaml(from_file)
    else:
        comp_list: list[ComponentReq] = [parse_component_spec(c) for c in components]
        reqs = Requirements(
            platform=platform,
            arch=arch,
            config=config,
            link=link,
            libcvc_deps=release or "",
            components=comp_list,
        )

    # --constraint narrows a requested component's versions; a pin already in
    # its spec still holds, since the resolver ANDs comma-joined constraints.
    for cname, cspec in constraints:
        matched = [c for c in reqs.components if cname in (c.name, c.display_name)]
        if not matched:
            raise click.UsageError(f"--constraint {cname}: not a requested component")
        for c in matched:
            c.version = f"{c.version},{cspec}" if c.version else cspec

    # ── CLI flag overrides ──
    #
    # When --from is used, the requirements file provides defaults for
    # platform/arch/config/link.  Explicit CLI flags take precedence.
    # For platform/arch, "auto" is the sentinel (default).  For config
    # and link, we check Click's ParameterSource to distinguish "user
    # passed --config debug" from "defaulted to release".
    if platform != "auto":
        reqs.platform = platform
    if arch != "auto":
        reqs.arch = arch
    if ctx.get_parameter_source("config") == click.core.ParameterSource.COMMANDLINE:
        reqs.config = config
    if ctx.get_parameter_source("link") == click.core.ParameterSource.COMMANDLINE:
        reqs.link = link

    # Resolve "auto" sentinels to concrete values.
    plat = reqs.platform if reqs.platform != "auto" else detect_platform()
    # 'auto' arch derives from the TARGET platform, not the host: a wasm target
    # is always wasm32 and 'any' is noarch, regardless of the machine running
    # install.  This mirrors how pack tags bundles (_detect_arch_for_platform);
    # using the host arch here made `install --platform wasm` (no --arch) resolve
    # for wasm/<host-arch>, which no wasm bundle (always wasm32) ever matched.
    arc = reqs.arch if reqs.arch != "auto" else _detect_arch_for_platform(plat)
    # wasm/wasi/cosmo ship static-only: build_recipe and pack force link: static,
    # so no bundle is ever published as shared for them.  Requesting the default
    # 'shared' (or even an explicit --link shared, which is unsatisfiable here)
    # would resolve nothing, so coerce to static to match what was published.
    if is_static_only_platform(plat) and reqs.link != "static":
        reqs.link = "static"

    click.echo(f"cvcpkg: resolving for {plat}/{arc}/{reqs.config}/{reqs.link}")
    click.echo(f"cvcpkg: target prefix: {prefix_path}")

    if not reqs.components:
        click.echo("cvcpkg: no components requested, nothing to do.")
        return

    # ── Fetch the catalog and resolve dependencies ──
    #
    # The catalog is a YAML index of all published component bundles.
    # We filter entries by the target platform tuple (platform/arch/
    # config/link), then run the backtracking SAT-style resolver to
    # pick compatible versions for all requested components.
    #
    # --source controls catalog source strategy:
    #   auto   → primary (cvcpkg.org) with GitHub Pages fallback
    #   server → cvcpkg.org only, no fallback
    #   github → GitHub Pages only, no fallback
    catalog_url = catalog or ""
    catalog_failed = False
    # Set on the default (root-authoritative) path when the root is a different
    # server: appended to the "nothing resolved" errors below.
    root_hint = ""
    if skip_catalog:
        catalog_failed = True
        cat = {"bundles": []}
    else:
        try:
            if catalog_url and Path(catalog_url).is_file():
                cat = load_catalog_from_file(catalog_url)
            elif catalog_url:
                # Explicit --catalog / CVCPKG_CATALOG_URL override: use it as-is.
                cat = fetch_catalog(catalog_url, cache_dir=default_cache_dir())
            else:
                # Default path: root-authoritative resolution (Phase 12) — the
                # configured root is authoritative for public packages, the
                # local/satellite server supplies org packages, with an offline
                # fallback to the local mirror.  No-op when root == server.
                from cvcpkg.catalog import fetch_authoritative_catalog

                root_hint = _root_resolution_hint()
                cat = fetch_authoritative_catalog(cache_dir=default_cache_dir())
        except Exception as exc:
            if not fallback_to_source:
                raise
            click.echo(f"cvcpkg: catalog unavailable ({exc}), will build from source.")
            catalog_failed = True
            cat = {"bundles": []}

    picked: dict[str, CatalogEntry] = {}
    source_only: list[str] = []
    # Build tools left out of the prefix on a variant clash (see _merge_build_tools):
    # run, not linked, so expected on PATH -- exempt from the unresolved check below.
    skipped_build_tools: set[str] = set()
    requested_names = [c.name for c in reqs.components]

    # A `redistributable: false` recipe (the NVIDIA CUDA toolkit) is never in
    # the catalog -- its license forbids publishing the built tree -- so it is
    # built here from its recipe, whose script downloads the payload from the
    # vendor under the vendor's license.  The resolver treats such a name as
    # satisfied (requested directly or as a catalog bundle's dependency, with
    # or without --fallback-to-source) and resolves its build and runtime deps
    # from the catalog (firefox-esr's build dep geckodriver, which its test
    # drives); local_built lists them, dependencies first.
    _local_rdirs = (
        _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes) if recipes_dirs else None
    )
    _local_memo: dict[str, list[str] | None] = {}
    # With --fallback-to-source, a name with no bundle for this platform but a
    # recipe that builds here is satisfied the same way: built locally, after
    # its build and runtime deps join the search (resolved from the catalog, or
    # source-built in turn). Without its build deps it was built against
    # whatever else the request pulled in, and a build dep nothing else needed
    # was simply missing (cython-cp312's setuptools under install-deps
    # numpy-cp312).
    _fallback_built: set[str] = set()

    def _local_only(name: str) -> list[str] | None:
        if name not in _local_memo:
            deps = not_redistributable_deps(name, _local_rdirs, plat)
            if deps is None and fallback_to_source:
                deps = source_build_deps(name, _local_rdirs, plat)
                if deps is not None:
                    _fallback_built.add(name)
            _local_memo[name] = deps
        return _local_memo[name]

    local_built: list[str] = []
    # --no-deps builds nothing locally, a never-published recipe included (it
    # downloads under the vendor's license and builds against its deps).
    local_lookup = _local_only if with_deps else None

    # Component requests qualified with an org (e.g. "cvc/libcvc") scope
    # candidate selection to that org for that name — see the org-qualified
    # spec bugfix below: without this, "cvc/libcvc" and "libcvc" were
    # indistinguishable to the resolver (ComponentReq carried no org), and if
    # multiple orgs (or the public catalog) ever published the same name, an
    # org-qualified request could silently resolve against the wrong one.
    # --org supplies a DEFAULT org for names that were not written as 'org/name';
    # an explicit org-qualified spec always wins over the flag (c.org or org).
    requested_org: dict[str, str] = {
        c.name: (c.org or org) for c in reqs.components if (c.org or org)
    }

    entries: list[CatalogEntry] = []
    if not catalog_failed:
        entries = catalog_entries(
            cat,
            platform=plat,
            arch=arc,
            build_type=reqs.config,
            link=reqs.link,
            # None keeps catalog_entries' own default (CVCPKG_TRUST_MIRROR, else
            # upstream wins).  Passed rather than exported: a process-global
            # flag would outlive this command and silently reinstate bundles an
            # upstream withdrew for every later resolution in the same process.
            trust_mirror=trust_mirror,
        )

        # Group candidate entries by component name for the resolver, scoping
        # to the requested org where one was specified for that name.
        candidates: dict[str, list] = {}
        for e in entries:
            wanted_org = requested_org.get(e.name)
            if wanted_org and e.org != wanted_org:
                continue
            candidates.setdefault(e.name, []).append(e)

        if not entries and not fallback_to_source:
            raise click.ClickException(
                "no bundles found in catalog for this platform tuple." + root_hint
            )

        if entries:
            from cvcpkg.resolver import resolve

            # Virtual names any candidate provides — a request may target one
            # of these even though no bundle is literally named that.
            virtual_names: set[str] = set()
            for e in entries:
                virtual_names.update(e.provides)

            # A build tool with no bundle for this config/link comes from the
            # nearest variant that has one (_resolve_build_tool_fallbacks).  It
            # is then absent from `candidates`, so the resolution below leaves
            # it alone, and its closure joins `picked` afterwards.
            tool_picked, tool_variants = _resolve_build_tool_fallbacks(
                [
                    c
                    for c in reqs.components
                    if c.name in build_tools
                    and c.name not in candidates
                    and c.name not in virtual_names
                ],
                cat,
                platform=plat,
                arch=arc,
                config=reqs.config,
                link=reqs.link,
                trust_mirror=trust_mirror,
                requested_org=requested_org,
                follow_deps=with_deps,
            )
            for name, (cfg, lnk) in sorted(tool_variants.items()):
                click.echo(
                    f"cvcpkg: build tool {name} has no {plat}/{arc}/{reqs.config}/{reqs.link} "
                    f"bundle; using its {cfg}/{lnk} one (a build tool is run, not linked)"
                )

            # Only resolve components that have candidates in the catalog,
            # either by concrete name or as a virtual package provider, or
            # that are satisfied without one (see _local_only).
            resolvable = [
                c
                for c in reqs.components
                if c.name in candidates
                or c.name in virtual_names
                or (local_lookup is not None and local_lookup(c.name) is not None)
            ]
            if resolvable:
                try:
                    result = resolve(
                        resolvable,
                        candidates,
                        local_only=local_lookup,
                        follow_deps=with_deps,
                        # A dependency on a name the prefix already fills keeps
                        # that bundle rather than adding another provider of it.
                        prefer=set(_installed_bundles(prefix_path)),
                    )
                except ResolveError as exc:
                    if not root_hint:
                        raise
                    raise ResolveError(f"{exc}{root_hint}") from exc
                picked = result.picked
                local_built = result.local
                for name, ahead in sorted(result.kept.items()):
                    click.echo(
                        f"cvcpkg: {name}: using {picked[name].name}, already in the prefix, "
                        f"over {', '.join(ahead)} (uninstall {picked[name].name} first "
                        f"to switch)"
                    )
            if tool_picked:
                skipped_build_tools = _merge_build_tools(
                    picked, tool_picked, tool_variants, config=reqs.config, link=reqs.link
                )

            # Components not in the catalog need source build.
            if fallback_to_source:
                source_only = [
                    c.name
                    for c in reqs.components
                    if c.name not in picked and c.name not in local_built
                ]
        elif fallback_to_source:
            source_only = requested_names
    else:
        # Catalog was unreachable -- all requested components must be
        # built from source (the fallback_to_source flag is already
        # verified above, so this branch is only reachable when the
        # flag is set).
        source_only = requested_names

    for name in local_built:
        if name in _fallback_built:
            click.echo(
                f"cvcpkg: {name} has no bundle for this platform; building it from "
                f"its recipe after its build and runtime deps (--fallback-to-source)."
            )
            continue
        click.echo(
            f"cvcpkg: {name} is not redistributable, so it is never published; "
            f"building it from its recipe, which downloads it from the vendor "
            f"under the vendor's license."
        )
    # Built after every catalog bundle is in place (the source loop runs last),
    # so a local build finds its catalog deps -- a wheel, its interpreter.
    source_only = local_built + [n for n in source_only if n not in local_built]

    # A recipe with `license_acceptance:` (msvc: Microsoft's Build Tools and
    # Windows SDK licenses) downloads its payload under terms only the user can
    # accept.  Get that yes for every such component before building anything;
    # cvcpkg never assumes it.
    _interactive = sys.stdin.isatty() and sys.stdout.isatty()
    for name, gate in license_gated_components(
        list(source_only),
        (
            _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes)
            if recipes_dirs
            else None
        ),
    ):
        try:
            how = require_license_acceptance(
                name,
                gate,
                accepted=accept_licenses,
                interactive=_interactive,
                confirm=lambda text: click.confirm(text, default=False),
            )
        except InstallError as exc:
            raise click.ClickException(str(exc)) from None
        if how != "prompt":
            via = "--accept-license" if how == "flag" else gate.env
            click.echo(f"cvcpkg: {name}: license accepted ({via}): {' '.join(gate.urls)}")

    if picked:
        click.echo(f"cvcpkg: resolved {len(picked)} component(s) from catalog:")
        # Stale-revision defence.  A report that `install openblas` resolved
        # +cvc.3 while +cvc.4/+cvc.5 were published could not be reproduced:
        # ordering tested correct, so the likely cause was a stale client-side
        # catalog — but the evidence was gone before that could be confirmed,
        # and "probably the cache" is not a fix.
        #
        # So instead of guessing, make the next occurrence diagnose itself: if
        # a strictly newer revision of the SAME variant is sitting in the very
        # catalog we resolved from, say so, loudly, at the moment it happens.
        # Under correct ordering this is silent unless a version was pinned —
        # by the user, which they can see in their own command line, or by a
        # picked bundle's required_deps (arisrvx 4.0.14's `libcvc ==4.0.14`
        # holds libcvc below 4.0.15) — so it costs nothing in the normal case
        # and turns a vague bug report into a one-line reproduction.
        _constrained = {c.name for c in reqs.components if c.version}
        for _e in picked.values():
            _constrained.update(d.name for d in _e.required_deps if d.version)
        for name in sorted(picked):
            entry = picked[name]
            display = entry.qualified_name if hasattr(entry, "qualified_name") else name
            click.echo(f"  {display} == {entry.version}")
            if not catalog_failed and name not in _constrained:
                newer = newer_revision_available(entries, entry)
                if newer is not None:
                    click.echo(
                        f"cvcpkg: WARNING: resolved {display} == {entry.version} but the "
                        f"catalog also lists {newer.version}, which is newer. No version "
                        f"was requested for {display}, so this should not happen: the "
                        f"catalog may be stale (a mirror or satellite lagging its "
                        f"upstream), or revision selection is wrong. Re-run with a fresh "
                        f"cache and report BOTH versions plus the catalog source below.",
                        err=True,
                    )
    if not with_deps:
        # Say what --no-deps left out, so a missing library is not a mystery
        # later.  A dep this install picks anyway (requested too, or provided by
        # a pick) is not left out.
        provided = set(picked)
        for entry in picked.values():
            provided.update(entry.provides)
        for name in sorted(picked):
            left_out = sorted({d.name for d in picked[name].required_deps} - provided)
            if left_out:
                click.echo(
                    f"cvcpkg: --no-deps: not installing {picked[name].name}'s runtime deps: "
                    + ", ".join(left_out)
                )
    if source_only:
        click.echo(
            f"cvcpkg: {len(source_only)} component(s) will be built from source: "
            + ", ".join(source_only)
        )
    # Every explicitly requested (non-excluded) component must have landed in
    # either `picked` or `source_only` — otherwise it was silently dropped
    # upstream (unresolvable name, org mismatch, ...) while OTHER requested
    # components still resolved, which used to report overall success anyway.
    # This is the actual safety net; don't remove it even if a future change
    # makes the org-qualified case above unreachable — a plain typo hits the
    # same gap.
    unresolved = [
        c
        for c in reqs.components
        if not c.exclude
        and c.name not in picked
        and c.name not in source_only
        and c.name not in skipped_build_tools
    ]
    # A bare Python library name (`install openpyxl`) matches nothing: only its
    # per-interpreter columns are packages.  Name them instead of reporting
    # "no bundles found", which reads like a platform problem.
    column_hints = (
        _python_column_hints(unresolved, entries, requested_org, _installed_bundles(prefix_path))
        if unresolved
        else {}
    )
    if not picked and not source_only and not column_hints:
        raise click.ClickException(
            "no bundles found in catalog for this platform tuple." + root_hint
        )
    if unresolved:
        if fallback_to_source or all(c.name in column_hints for c in unresolved):
            # No recipe is named after the bare library either, so
            # --fallback-to-source would not build it.
            hint = ""
        elif not with_deps:
            hint = " (--no-deps installs prebuilt bundles only)"
        else:
            hint = " (pass --fallback-to-source to build it from source instead)"
        raise click.ClickException(
            "requested component(s) not found in the catalog for this platform tuple: "
            + ", ".join(c.display_name for c in unresolved)
            + hint
            + "".join(f"\n{column_hints[c.name]}" for c in unresolved if c.name in column_hints)
        )

    # ── Conflict check ──
    #
    # Before touching the filesystem, verify that no package we are
    # about to install declares a conflict with:
    #   (a) another package in the current install set, or
    #   (b) a package already present in the prefix (via lockfile).
    #
    # Conflict data comes from local recipe files.  Resolve the recipe dirs
    # unconditionally: pip and frozen-binary installs bundle the recipes, so
    # the default lookup usually succeeds and declared conflicts/provides
    # slots (e.g. pytest-cp311 vs pytest-cp313 both owning bin/pytest) are
    # actually enforced. When no recipe dir can be found the check still
    # degrades to a no-op inside _check_conflicts -- but only because we catch
    # here: _resolve_recipes_dirs RAISES rather than returning empty. Without
    # the catch, a plain `cvcpkg install <pkg>` run outside a checkout resolved
    # the entire dependency set and THEN aborted with "could not find recipes
    # directory", failing an advisory check that _check_conflicts is explicitly
    # willing to skip.
    try:
        rdirs: list[Path] | None = _resolve_recipes_dirs(
            recipes_dirs, no_default=no_default_recipes
        )
    except click.ClickException:
        rdirs = None
    _check_conflicts(
        list(picked.keys()) + list(source_only),
        prefix_path,
        rdirs,
        # The catalog's own conflicts/provides, so a package newer than the
        # recipes this client bundles is still checked.
        picked=picked if not catalog_failed else None,
        entries=entries if not catalog_failed else None,
    )

    # ── Download and extract each resolved bundle ──
    cache_dir = default_cache_dir()
    lock_entries: list[LockEntry] = []
    rdirs = (
        _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes) if recipes_dirs else None
    )

    # Fetch mirror list for failover downloads.
    server_url = os.environ.get("CVCPKG_SERVER_URL", "")
    mirror_urls: list[str] = []
    if server_url:
        mirror_urls = _fetch_mirror_urls(server_url, os.environ.get("CVCPKG_TOKEN"))

    for name in sorted(picked):
        entry = picked[name]
        # Inject mirror download URLs as fallbacks.
        if mirror_urls and entry.archive_url:
            fname = entry.archive_url.rsplit("/", 1)[-1]
            for murl in mirror_urls:
                fallback = f"{murl.rstrip('/')}/v1/mirror/download/{fname}"
                if fallback not in entry.mirror_urls:
                    entry.mirror_urls.append(fallback)
        # *name* is the needed name, which a provider fills under its own
        # (libcvc-cuda for libcvc); what lands in the prefix is entry.name.
        via = f" (for {name})" if entry.name != name else ""
        click.echo(f"cvcpkg: installing {entry.name} {entry.version}{via} ...")
        try:
            install_entry(
                entry,
                prefix_path,
                cache_dir,
                verify_signatures=verify_signatures or require_signatures,
                require_signatures=require_signatures,
                target_platform=plat,
            )
        except (InstallError, IntegrityError) as exc:
            if not fallback_to_source:
                raise
            click.echo(f"cvcpkg: download failed for {entry.name} ({exc}), building from source...")
            build_from_source_fallback(
                entry.name,
                prefix_path,
                platform=plat,
                config=reqs.config,
                link=reqs.link,
                recipes_dirs=rdirs,
            )
            lock_entries.append(
                LockEntry(
                    name=entry.name,
                    version=entry.version,
                    upstream_version=entry.upstream_version,
                    source_release="source-build",
                    sha256="",
                    size_bytes=0,
                    archive_url="",
                )
            )
            continue
        lock_entries.append(
            LockEntry(
                name=entry.name,
                version=entry.version,
                upstream_version=entry.upstream_version,
                source_release=entry.source_release,
                sha256=entry.sha256,
                size_bytes=entry.size_bytes,
                archive_url=entry.archive_url,
            )
        )

    # ── Build from source for components not in the catalog ──
    for name in source_only:
        click.echo(f"cvcpkg: building {name} from source...")
        build_from_source_fallback(
            name,
            prefix_path,
            platform=plat,
            config=reqs.config,
            link=reqs.link,
            recipes_dirs=rdirs,
        )
        lock_entries.append(
            LockEntry(
                name=name,
                version="source",
                upstream_version="",
                source_release="source-build",
                sha256="",
                size_bytes=0,
                archive_url="",
            )
        )

    # ── Write lockfile ──
    #
    # The lockfile records exactly which bundles were installed, their
    # SHA-256 hashes, and archive URLs.  It enables 'cvcpkg verify'
    # (integrity check) and 'cvcpkg sync' (re-download missing bundles).
    # It is the record of the whole prefix, so entries from earlier installs
    # are kept; a bundle installed now replaces its old entry.
    lock = Lockfile(
        platform=plat,
        arch=arc,
        config=reqs.config,
        link=reqs.link,
        catalog_revision=cat.get("revision", 0),
        bundles=lock_entries,
    )
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    kept = 0
    if lock_path.is_file():
        try:
            previous = Lockfile.read(lock_path)
        except SchemaError as exc:
            click.echo(
                f"cvcpkg: warning — replacing an unreadable lockfile at {lock_path}: {exc}",
                err=True,
            )
        else:
            old_tuple = (previous.platform, previous.arch, previous.config, previous.link)
            if old_tuple != (plat, arc, reqs.config, reqs.link):
                click.echo(
                    "cvcpkg: warning — this prefix's lockfile was written for "
                    f"{'/'.join(old_tuple)}, not {plat}/{arc}/{reqs.config}/{reqs.link}; "
                    "keeping its entries",
                    err=True,
                )
            lock = lock.merge(previous)
            kept = len(lock.bundles) - len(lock_entries)
    lock.write(lock_path)
    detail = (
        f" ({kept} entr{'y' if kept == 1 else 'ies'} kept from earlier installs)" if kept else ""
    )
    click.echo(f"cvcpkg: lockfile written to {lock_path}{detail}")

    # ── Write the CMake package config into the prefix ──
    #
    # So downstream projects can `find_package(cvcpkg CONFIG REQUIRED)`
    # (or the libcvc-deps compat name) with no manual CMAKE_PREFIX_PATH.
    try:
        from cvcpkg import __version__
        from cvcpkg.cmake_config import write_cmake_config

        write_cmake_config(prefix_path, __version__)
        click.echo(f"cvcpkg: CMake config written to {prefix_path / 'lib' / 'cmake' / 'cvcpkg'}")
    except OSError as exc:
        click.echo(f"cvcpkg: warning — could not write CMake config: {exc}", err=True)

    # ── OpenBSD: bake absolute RPATHs so the prefix works without activation ──
    #
    # OpenBSD's ld.so does not expand $ORIGIN, so the build-time relocation is
    # inert there (openbsd is excluded from builder._ELF_RPATH_PLATFORMS).  Now
    # that the destination prefix is concrete and all bundles have merged into
    # one <prefix>/lib, rewrite every ELF object's RPATH to that absolute lib
    # dir so a bare `<prefix>/bin/python` — or a Python extension pulling in
    # libhdf5 → libz — resolves its libraries with NO LD_LIBRARY_PATH.  This is
    # the "different mechanism" the _ELF_RPATH_PLATFORMS comment refers to.
    #
    # Best-effort: it needs patchelf.  Prefer one already in the prefix (a
    # cvcpkg-installed one, e.g. bootstrapped as a host tool) then PATH; without
    # it the activation script's LD_LIBRARY_PATH stays the fallback.
    if plat == "openbsd":
        from cvcpkg.builder import _find_patchelf, _patch_elf_rpath_absolute

        pe = _find_patchelf(prefix_path)
        if pe:
            n = _patch_elf_rpath_absolute(
                prefix_path, [prefix_path / "lib", prefix_path / "lib64"], pe
            )
            click.echo(
                f"cvcpkg: openbsd — baked absolute RPATH into {n} ELF object(s) "
                f"→ {prefix_path / 'lib'}"
            )
        else:
            click.echo(
                "cvcpkg: openbsd — patchelf not found; the prefix's libraries "
                f"resolve only after `source {prefix_path / 'bin' / 'activate'}` "
                "(sets LD_LIBRARY_PATH). Install patchelf for activation-free use.",
                err=True,
            )

    # ── Write activation scripts ──
    #
    # Users can `source <prefix>/bin/activate` (POSIX) or
    # `. <prefix>\Scripts\Activate.ps1` (Windows) to put the prefix on
    # PATH / CMAKE_PREFIX_PATH / PKG_CONFIG_PATH / *LIBRARY_PATH.
    try:
        from cvcpkg.activate import write_activate_scripts

        written = write_activate_scripts(prefix_path, platform=plat)
        if written:
            click.echo(f"cvcpkg: activation scripts written ({len(written)} files)")
            hint = _activation_hint(plat, prefix_path)
            if hint:
                click.echo(f"cvcpkg: activate with: {hint}")
    except OSError as exc:
        click.echo(f"cvcpkg: warning — could not write activate scripts: {exc}", err=True)

    # ── Strip the build prefix ──
    #
    # Prune a build-dependency closure (host tools, staged sources) that shipped
    # *inside* this prefix: it is a build-time byproduct, not part of the
    # deliverable.  --keep-build-prefix retains it, e.g. to ship sources.
    #
    # No owned_prefix is passed: install never creates a build prefix of its
    # own (build_from_source_fallback builds straight into prefix_path), so the
    # only prefix it may strip is one that arrived in the package.  The record
    # ships inside the package and its `prefix:` is an absolute path from the
    # BUILD machine -- strip_host_tools refuses anything outside this prefix,
    # which previously let an install delete the builder's directory.
    try:
        from cvcpkg.host_tools import strip_host_tools

        stripped = strip_host_tools(prefix_path, keep=keep_build_prefix)
        if stripped is not None:
            click.echo(f"cvcpkg: stripped build prefix {stripped}")
    except OSError as exc:
        click.echo(f"cvcpkg: warning — could not strip the build prefix: {exc}", err=True)

    # ── Lifecycle hooks: effects outside the prefix (cvcpkg.lifecycle) ──
    installed_now = [e.name for e in picked.values()] + list(source_only)
    _run_lifecycle_installs(prefix_path, installed_now, requested_names, params)

    click.echo(
        f"cvcpkg: done -- {len(picked) + len(source_only)} component(s) installed to {prefix_path}"
    )

    # Opt-in telemetry (Phase 2): fire-and-forget, only when the user set
    # CVCPKG_TELEMETRY=1.  Never raises, never slows the install by more
    # than a few seconds, sends only anonymous environment facts.
    from cvcpkg.cli._telemetry import maybe_send_telemetry

    maybe_send_telemetry(os.environ.get("CVCPKG_SERVER_URL", ""))


def _run_lifecycle_installs(
    prefix_path: Path,
    installed: list[str],
    requested: list[str],
    param_args: tuple[str, ...],
) -> None:
    """Run the install hook of each package just installed that declares one.

    Parameter values already recorded in the prefix win: a re-run converges the
    same external state instead of creating a second one, and a --param that
    disagrees with the record is refused (uninstall first).
    """
    from cvcpkg.lifecycle import (
        LifecycleError,
        load_lifecycle,
        parse_param_args,
        read_state,
        run_script,
        write_state,
    )

    try:
        given = parse_param_args(param_args, requested)
        hooked = [
            lc
            for lc in (load_lifecycle(prefix_path, n) for n in dict.fromkeys(installed))
            if lc is not None
        ]
        declared = {lc.package: {p.name for p in lc.params} for lc in hooked}
        # Every --param must land somewhere: a typo must not be dropped silently.
        for arg in param_args:
            pkg, colon, key = arg.partition("=")[0].rpartition(":")
            if colon and key not in declared.get(pkg, set()):
                raise LifecycleError(f"{pkg} declares no lifecycle parameter {key!r}")
            if not colon and not any(key in d for d in declared.values()):
                raise LifecycleError(
                    f"no package being installed declares a lifecycle parameter {key!r}"
                )
        for lc in hooked:
            wanted = {
                k: v for k, v in given.get(lc.package, {}).items() if k in declared[lc.package]
            }
            state = read_state(prefix_path, lc.package)
            if state and state.get("params"):
                recorded = {str(k): str(v) for k, v in state["params"].items()}
                changed = {k: v for k, v in wanted.items() if recorded.get(k) != v}
                if changed:
                    raise LifecycleError(
                        f"{lc.package} is already installed here with "
                        + ", ".join(f"{k}={recorded.get(k)!r}" for k in sorted(changed))
                        + "; uninstall it first to change "
                        + ", ".join(sorted(changed))
                    )
                wanted = recorded
            values = lc.resolve(wanted)
            if lc.install is None:
                write_state(prefix_path, lc.package, values, "installed")
                continue
            click.echo(
                f"cvcpkg: running {lc.package}'s install hook ("
                + ", ".join(f"{k}={v}" for k, v in values.items())
                + ") ..."
            )
            # Recorded before the run, so a failed or interrupted hook can
            # still be torn down by uninstall with the same values.
            write_state(prefix_path, lc.package, values, "installing")
            proc = run_script(prefix_path, lc, "install", values)
            if proc.returncode != 0:
                write_state(prefix_path, lc.package, values, "failed")
                raise LifecycleError(
                    f"{lc.package}'s install hook exited {proc.returncode}; its files are "
                    f"installed and its parameters recorded.  Re-run the install to retry, "
                    f"or `cvcpkg uninstall {lc.package} --prefix {prefix_path}` to clean up."
                )
            write_state(prefix_path, lc.package, values, "installed")
            click.echo(f"cvcpkg: {lc.package}'s install hook finished")
    except LifecycleError as exc:
        raise click.ClickException(str(exc)) from exc


def _root_resolution_hint() -> str:
    """Explain root-authoritative resolution when the root is another server.

    With ``CVCPKG_SERVER_URL`` set and ``CVCPKG_ROOT_URL`` left at its default,
    every PUBLIC bundle comes from cvcpkg.org and the configured server's own
    public bundles are ignored (docs/clusters-and-federation.md).  Pointing the
    client at a standalone registry -- a dev server, say -- then fails on
    packages that registry has and the root lacks, with nothing saying where the
    catalog came from.  Empty when there is no separate root.
    """
    from cvcpkg.config import (
        default_catalog_url,
        default_root_catalog_url,
        default_root_url,
        default_server_url,
    )

    if default_root_catalog_url() == default_catalog_url():
        return ""
    server, root = default_server_url(), default_root_url()
    return (
        f"\nPublic packages resolve from the root registry {root} (CVCPKG_ROOT_URL); "
        f"{server} supplies only organization packages.  To install {server}'s own "
        f"public packages, set CVCPKG_ROOT_URL={server}."
    )


def _activation_hint(plat: str, prefix: Path) -> str:
    """Return a copy-pasteable activate command for the user."""
    if plat == "windows":
        return f". {prefix}\\Scripts\\Activate.ps1"
    return f"source {prefix}/bin/activate"


def _installed_bundles(prefix_path: Path | None) -> dict[str, str]:
    """``{bundle name: version}`` from the prefix's lockfile; empty without one."""
    from cvcpkg.lockfile import Lockfile

    if prefix_path is None:
        return {}
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    if not lock_path.is_file():
        return {}
    try:
        return {b.name: b.version for b in Lockfile.read(lock_path).bundles}
    except Exception:
        return {}


# `<name>-cp311` / `-cp312` / `-cp313` / `-cp313t`: one column per CPython
# recipe (tools/gen_python_recipes.py).  Script-less library columns declare no
# `provides: [<name>]`, so the bare name is no package at all.
_PYTHON_COLUMN = re.compile(r"-cp(\d+)(t?)$")


def _python_column_hints(
    unresolved: list[ComponentReq],
    entries: list[CatalogEntry],
    requested_org: dict[str, str],
    installed: dict[str, str],
) -> dict[str, str]:
    """``{name: hint}`` for each unresolved name with ``<name>-cpNN[t]`` columns.

    The hint lists the columns *entries* (this platform tuple) has and gives
    example commands: the column of an interpreter already in the prefix, else
    of the newest one with the GIL, and the column of the interpreter the
    ``python3`` meta runs.  A name with no column is left out, so its error
    stays as it was.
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
        org = requested_org.get(req.name)
        # column name -> (cpython version, "t" when free-threaded)
        columns: dict[str, tuple[int, str]] = {}
        for e in entries:
            m = _PYTHON_COLUMN.search(e.name)
            if m and e.name[: m.start()] == req.name and not (org and e.org != org):
                columns[e.name] = (int(m.group(1)), m.group(2))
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
            why = f"installs {interp[example]} with it"
        lines = [
            f"  {req.name} is a Python library, published once per interpreter as "
            f"{', '.join(order)}; no package is named {req.name} itself. "
            f"Install the column for your interpreter, e.g.:",
            f"    cvcpkg install {qual}{example}{req.version}    ({why})",
        ]
        python3_col = next((col for col in order if interp[col] == python3_runs), "")
        if python3_col:
            lines.append(
                f"    cvcpkg install python3 {qual}{python3_col}{req.version}    "
                f"(for a bare python3, which runs {python3_runs})"
            )
        hints[req.name] = "\n".join(lines)
    return hints


def _installed_exclusivity(
    prefix_path: Path | None,
    name: str,
    version: str,
    entries: list[CatalogEntry],
) -> tuple[list[str], list[str]]:
    """``(conflicts, provides)`` of a package already in the prefix.

    The union of what its installed manifest records (bundles built since the
    manifest carries ``conflicts``; ``provides`` for much longer) and what the
    catalog says about the installed version, or about the newest version when
    the installed one is no longer listed.  A package built from source has no
    catalog entry, so its manifest is all there is.
    """
    import yaml

    from cvcpkg.semver import version_sort_key

    conflicts: set[str] = set()
    provides: set[str] = set()
    if prefix_path is not None:
        mpath = prefix_path / "share" / "libcvc-deps" / name / "manifest.yaml"
        if mpath.is_file():
            try:
                data = yaml.safe_load(mpath.read_text(encoding="utf-8")) or {}
            except Exception:
                data = {}
            if isinstance(data, dict):
                contents = data.get("contents") or {}
                conflicts.update(str(c) for c in data.get("conflicts") or [] if c)
                provides.update(
                    str(s) for s in (data.get("provides") or contents.get("provides") or []) if s
                )
    same_name = [e for e in entries if e.name == name]
    exact = [e for e in same_name if e.version == version]
    chosen = (
        exact
        or sorted(
            same_name, key=lambda e: version_sort_key(e.version, e.cvc_revision), reverse=True
        )[:1]
    )
    for e in chosen:
        conflicts.update(e.conflicts or [])
        provides.update(e.provides or [])
    return sorted(conflicts), sorted(provides)


def _check_conflicts(
    installing: list[str],
    prefix_path: Path | None,
    recipe_dirs: list[Path] | None,
    picked: dict[str, CatalogEntry] | None = None,
    entries: list[CatalogEntry] | None = None,
) -> None:
    """Raise when any package in *installing* conflicts with another package
    being installed or with an already-installed package.

    Two sources of declarations, combined:

    * the catalog: *picked* (the resolved entries) and *entries* (every entry
      for this platform tuple) carry each bundle's ``conflicts`` and
      ``provides``; packages already in the prefix are described by their
      installed manifests and their catalog entries.  This works whatever
      recipes the client bundles, and a declaration on either side fires;
    * local recipes in *recipe_dirs* (the bundled recipes, a checkout, or
      ``--recipes-dir``), which also cover packages built from source.

    *picked* is keyed by the name the resolver needed, which a provider fills
    under its own name (``libcvc`` -> the ``libcvc-cuda`` bundle).  A name in
    *installing* that is a key of *picked* stands for that bundle's name, and
    every comparison is by bundle name: what the lockfile records.  Keyed by
    the needed name, the installed CPU ``libcvc`` was never compared with the
    ``libcvc-cuda`` picked for ``libcvc``, and installed over it.

    Skips the check when neither source is available.
    """
    if not installing or (not recipe_dirs and picked is None):
        return

    from cvcpkg.catalog import exclusive_with

    # Bundle name -> the needed names it was picked to provide, if not its own.
    provides_for: dict[str, list[str]] = {}
    if picked:
        for key, entry in sorted(picked.items()):
            if key != entry.name:
                provides_for.setdefault(entry.name, []).append(key)
        installing = list(dict.fromkeys(picked[n].name if n in picked else n for n in installing))
    installing_set = set(installing)

    # What is already installed in the prefix (lockfile).
    installed = _installed_bundles(prefix_path)

    conflict_map: dict[str, set[str]] = {}
    if recipe_dirs:
        from cvcpkg.builder import collect_recipe_conflicts

        for pkg, others in collect_recipe_conflicts(installing, recipe_dirs).items():
            conflict_map.setdefault(pkg, set()).update(others)

    if picked is not None:
        relations: dict[str, tuple[list[str], list[str]]] = {
            entry.name: (list(entry.conflicts or []), list(entry.provides or []))
            for entry in picked.values()
        }
        for name, version in installed.items():
            if name not in relations:
                relations[name] = _installed_exclusivity(prefix_path, name, version, entries or [])
        for pkg, others in exclusive_with(relations).items():
            if pkg in installing_set:
                conflict_map.setdefault(pkg, set()).update(others)

    for pkg in sorted(conflict_map):
        if pkg not in installing_set:
            continue
        for conflict in sorted(conflict_map[pkg]):
            if conflict == pkg:
                continue
            if conflict in installing_set:
                raise click.ClickException(
                    f"{pkg!r} conflicts with co-requested package {conflict!r}.\n"
                    f"You cannot install both at the same time.\n"
                    f"Remove {conflict!r} from the install request and retry."
                )
            if conflict in installed:
                prefix_str = str(prefix_path) if prefix_path else "<prefix>"
                via = ", ".join(repr(n) for n in provides_for.get(pkg, []))
                raise click.ClickException(
                    f"{pkg!r} conflicts with installed package {conflict!r}.\n"
                    + (f"{pkg!r} was picked to provide {via}.\n" if via else "")
                    + f"To install {pkg!r}, first uninstall the conflicting package:\n"
                    f"  cvcpkg uninstall {conflict} --prefix {prefix_str}\n"
                    f"Then retry:\n"
                    f"  cvcpkg install {pkg} --prefix {prefix_str}\n"
                    f"(If {conflict!r} was built from source it has no archive to "
                    f"remove files from; install into a fresh --prefix instead.)"
                )


# ── install-deps ────────────────────────────────────────────────


def _install_deps_search_dirs(
    recipe_dir: Path,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
) -> list[Path]:
    """Recipe directories to classify a recipe's depends.build tools against.

    The resolved recipe search path, plus the target recipe's own parent — its
    siblings (cmake/ninja/…) live there, so classification still works when the
    recipe was given as a bare path outside any --recipes-dir.  Returns an empty
    list only if nothing resolves, in which case classification is skipped.
    """
    try:
        dirs = _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes)
    except click.ClickException:
        dirs = []
    parent = recipe_dir.parent
    if parent not in dirs:
        dirs = [*dirs, parent]
    return dirs


def _find_dep_recipe(name: str, dirs: list[Path]):  # -> Recipe | None
    """Load the recipe for dependency *name* from *dirs* (later dirs win), or None.

    The org qualifier on an ``org/name`` dependency is ignored for the directory
    lookup (the recipe dir is named for the recipe, not the org).  A load failure
    is swallowed and reported as "not found" — classification is best-effort and
    must never abort the install.
    """
    from cvcpkg.builder import Recipe

    key = name.rsplit("/", 1)[-1]
    for d in reversed(dirs):
        candidate = d / key
        if (candidate / "recipe.yaml").is_file():
            try:
                return Recipe.load(candidate)
            except Exception:
                return None
    return None


def _is_build_tool_recipe(recipe) -> bool:  # recipe: Recipe | None
    """True for a recipe whose bundles are run or staged by a build, not linked.

    ``build_type_independent`` marks them: cmake, ninja, meson, pkg-config, perl,
    msys2, nasm, the autotools, the ``*-src`` source packages.  Libraries (zlib,
    openssl) and interpreters with debug builds (python312) are not marked, so a
    library listed under depends.build to be linked statically never changes
    variant.
    """
    if recipe is None:
        return False
    build = recipe.raw.get("build") or {}
    return bool(build.get("build_type_independent"))


def _build_tool_variants(config: str, link: str) -> list[tuple[str, str]]:
    """The other (config, link) variants a build tool may come from, nearest first."""
    other_link = "static" if link == "shared" else "shared"
    other_config = "debug" if config == "release" else "release"
    return [(config, other_link), (other_config, link), (other_config, other_link)]


def _same_bundle(a: CatalogEntry, b: CatalogEntry) -> bool:
    if a.sha256 and b.sha256:
        return a.sha256 == b.sha256
    return bool(a.archive_url) and a.archive_url == b.archive_url


def _resolve_build_tool_fallbacks(
    tool_reqs: list,  # list[ComponentReq]
    cat: dict,
    *,
    platform: str,
    arch: str,
    config: str,
    link: str,
    trust_mirror: bool | None,
    requested_org: dict[str, str],
    follow_deps: bool = True,
) -> tuple[dict[str, CatalogEntry], dict[str, tuple[str, str]]]:
    """Resolve build tools that have no bundle for this config/link from another.

    A build tool is run during the build and never linked into the deliverable,
    so any variant of it built for this platform/arch serves.  Several are
    published for only some tuples: on Windows pkg-config and msys2 have only
    release/shared bundles, so a static or debug install-deps used to fail with
    "not found in the catalog for this platform tuple".

    Each tool resolves, with its own runtime closure (alone under --no-deps:
    *follow_deps* False), in the nearest variant that has it (see
    _build_tool_variants).  Returns the picked entries and, per tool, the
    (config, link) it came from.
    """
    from cvcpkg.catalog import catalog_entries
    from cvcpkg.resolver import resolve

    picked: dict[str, CatalogEntry] = {}
    used: dict[str, tuple[str, str]] = {}
    remaining = list(tool_reqs)
    for cfg, lnk in _build_tool_variants(config, link):
        if not remaining:
            break
        candidates: dict[str, list[CatalogEntry]] = {}
        for e in catalog_entries(
            cat, platform=platform, arch=arch, build_type=cfg, link=lnk, trust_mirror=trust_mirror
        ):
            wanted_org = requested_org.get(e.name)
            if wanted_org and e.org != wanted_org:
                continue
            candidates.setdefault(e.name, []).append(e)
        here = [c for c in remaining if c.name in candidates]
        if not here:
            continue
        for name, entry in resolve(here, candidates, follow_deps=follow_deps).picked.items():
            prev = picked.get(name)
            if prev is not None and not _same_bundle(prev, entry):
                raise click.ClickException(
                    f"build tools from different variants both need {name} "
                    f"({prev.build_type}/{prev.link} and {entry.build_type}/{entry.link}); "
                    f"one prefix cannot hold both"
                )
            picked[name] = entry
        for c in here:
            used[c.name] = (cfg, lnk)
        remaining = [c for c in remaining if c.name not in candidates]
    return picked, used


def _merge_build_tools(
    picked: dict[str, CatalogEntry],
    tool_picked: dict[str, CatalogEntry],
    tool_variants: dict[str, tuple[str, str]],
    *,
    config: str,
    link: str,
) -> set[str]:
    """Add the build tools' closure to *picked*, isolating a mixed-variant clash.

    A tool from another variant brings that variant's runtime deps (cmake's curl
    or openssl). Where the install already resolved the same name for its own
    config/link, the two are different bundles of one package and cannot share a
    prefix. A build tool is run, not linked, so rather than fail the whole install
    (the old behaviour), leave the fallback tools out of the prefix and rely on
    them being on PATH -- the CI build-tools prefix, or the system. The target
    keeps its own variant of the clashing dependency, which is the one it links.

    This is what lets a static install succeed on a platform that publishes no
    static bundle for a build tool (e.g. macOS cmake/perl are shared-only): the
    shared cmake would otherwise drag shared openssl into a prefix whose target
    needs static openssl.

    Returns the names of build tools left out of the prefix (empty unless a clash
    occurred). The caller exempts them from the "requested but unresolved" check:
    they are run, not installed, so they are expected on PATH.
    """
    clashes = sorted(
        n for n, e in tool_picked.items() if n in picked and not _same_bundle(picked[n], e)
    )
    if clashes:
        tools = ", ".join(f"{n} ({c}/{lk})" for n, (c, lk) in sorted(tool_variants.items()))
        click.echo(
            f"cvcpkg: build tool(s) {tools} have no {config}/{link} bundle, and their "
            f"fallback variant needs {', '.join(clashes)} which this install resolves as "
            f"{config}/{link}; not installing those tools into the prefix -- they must be "
            f"on PATH (the CI build-tools prefix, or the system)."
        )
        return set(tool_variants)
    for name, entry in tool_picked.items():
        picked.setdefault(name, entry)
    return set()


@cli.command("install-deps")
@click.argument("recipe")
@_prefix_opt
@click.option(
    "--release",
    metavar="VER",
    help="Pin to a specific libcvc-deps release version (e.g. 1.2.0).",
)
@_platform_opt
@click.option(
    "--arch",
    type=click.Choice(_VALID_ARCHES, case_sensitive=False),
    default="auto",
    help="Target architecture.  'auto' detects the current CPU.",
)
@_config_opt
@_link_opt
@click.option(
    "--catalog", metavar="URL", help="Override catalog URL or path to a local catalog YAML file."
)
@click.option(
    "--catalog-revision", type=int, metavar="REV", help="Pin to a specific catalog revision number."
)
@click.option(
    "--source",
    type=click.Choice(["auto", "server", "github"], case_sensitive=False),
    default="auto",
    help="Catalog source strategy (see 'cvcpkg install').",
)
@click.option("--ignore-abi", is_flag=True, help="Skip ABI compatibility checks.")
@click.option(
    "--verify-signatures/--no-verify-signatures",
    default=False,
    help="Verify Ed25519 signatures on downloaded archives when present.",
)
@click.option(
    "--require-signatures",
    is_flag=True,
    default=False,
    help="Require a valid Ed25519 signature on every archive.",
)
@click.option(
    "--fallback-to-source/--no-fallback-to-source",
    default=False,
    help="Build from source recipe when no prebuilt binary is available.",
)
@_accept_license_opt
@_recipes_dir_opt
@_no_default_recipes_opt
@_local_opt
@click.option(
    "--include-host-tools",
    is_flag=True,
    default=False,
    help="Also install the recipe's host tools (cmake/ninja/swig/…) — both the "
    "host_tools: role and, when cross-compiling, depends.build entries that have "
    "no build for the target.  Off by default: those are build tools, normally "
    "provided by the system/CI.  When cross-compiling they resolve for the host "
    "(see --host-platform), not the target.",
)
@click.option(
    "--host-platform",
    default="",
    help="Host platform for cross-compilation (e.g. linux, macos, windows).  When "
    "the target platform differs from this, depends.build entries with no build "
    "for the target (cmake/ninja/… — host tools placed under depends.build by "
    "convention) are treated as host tools: excluded by default, or resolved for "
    "this host with --include-host-tools.  Defaults to the detected host.",
)
@click.option(
    "--trust-mirror/--no-trust-mirror",
    default=None,
    help="Accept a mirror's ruling over its upstream's (see 'cvcpkg install').",
)
def install_deps(
    recipe: str,
    prefix: str,
    release: str | None,
    platform: str,
    arch: str,
    config: str,
    link: str,
    catalog: str | None,
    catalog_revision: int | None,
    source: str,
    ignore_abi: bool,
    verify_signatures: bool,
    require_signatures: bool,
    fallback_to_source: bool,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
    local_mode: bool,
    include_host_tools: bool,
    host_platform: str,
    trust_mirror: bool | None,
    accept_licenses: tuple[str, ...] = (),
) -> None:
    """Install a recipe's dependency closure into --prefix.

    "Just recipes": instead of listing components in a cvc-requirements.yaml,
    point at a recipe and cvcpkg installs the components it depends on — its
    build + runtime deps, transitively resolved — into --prefix, so you can build
    the recipe's own source (e.g. a CI checkout of it) against them.

    RECIPE is a path to a recipe.yaml, a directory containing one, or a recipe
    name resolved against the default / --recipes-dir recipes.

    A dep's version: constraint in the recipe (==4.0.14+cvc.2, ^3.0, >=1.2)
    holds, as it would on the command line of 'cvcpkg install'; if no published
    bundle meets it, the install fails rather than taking another version.

    Host-tool deps (cmake/ninja/swig/…) are excluded by default — provide those
    from the system/CI; pass --include-host-tools to install them too.  All other
    flags mirror 'cvcpkg install' and are forwarded to it.

    When cross-compiling (e.g. --platform wasm on a linux host), a depends.build
    entry whose recipe has no build for the target platform is a host build tool
    (cmake/ninja are placed under depends.build by convention, not host_tools:).
    It cannot resolve for the target, so it is treated exactly like the
    host_tools: role — excluded by default, or resolved for the host platform
    (see --host-platform) with --include-host-tools.  The target's own libraries
    (deps that DO have a target build) still resolve for the target.

    \b
    Example — install libcvc's deps, then build libcvc against them:
      cvcpkg install-deps cvcpkg/recipes/libcvc --prefix ./deps --config release
      cvcpkg build libcvc --recipes-dir cvcpkg/recipes --no-deps --prefix ./deps
      # (or drive CMake directly: -DCMAKE_PREFIX_PATH=$PWD/deps)
    \b
    Cross-compile: install VTK's wasm libraries; cmake/ninja come from the host:
      cvcpkg install-deps recipes/vtk --platform wasm --arch wasm32 --prefix ./deps
    """
    from cvcpkg.builder import Recipe, _dep_specs_for_role, recipe_serves_platform
    from cvcpkg.platform import detect_platform

    # ── Resolve RECIPE: a recipe.yaml path, a dir containing one, or a name ──
    p = Path(recipe)
    if p.is_file():
        recipe_dir = p.parent
    elif (p / "recipe.yaml").is_file():
        recipe_dir = p
    else:
        recipe_dir = None
        # _resolve_recipes_dirs already prepends the default (bundled/discovered)
        # recipes unless --no-default-recipes, then appends the overlays. (Passing
        # no_default positionally was a TypeError — it is keyword-only.)
        for d in _resolve_recipes_dirs(recipes_dirs, no_default=no_default_recipes):
            if (d / recipe / "recipe.yaml").is_file():
                recipe_dir = d / recipe
                break
        if recipe_dir is None:
            raise click.ClickException(f"install-deps: recipe not found: {recipe!r}")

    r = Recipe.load(recipe_dir)
    plat = platform if platform != "auto" else detect_platform()
    host_plat = host_platform or detect_platform()

    role_specs = {
        role: _dep_specs_for_role(r, role, plat) for role in ("build", "runtime", "host_tools")
    }
    build_names = set(role_specs["build"])
    runtime_names = set(role_specs["runtime"])
    host_tool_names = set(role_specs["host_tools"])

    # The recipe's version: pins, per dep across its roles.  They go to install
    # as --constraint: forwarding bare names resolved the newest bundle whatever
    # the recipe said (txwtf-cp312's ==4.0.14 libcvc/pycvc pins got 4.0.15).
    pins: dict[str, list[str]] = {}
    for specs in role_specs.values():
        for name, name_specs in specs.items():
            have = pins.setdefault(name, [])
            have.extend(s for s in name_specs if s not in have)

    # When cross-compiling, a depends.build entry whose recipe has no build for
    # the target platform is a host build tool (cmake/ninja/… — placed under
    # depends.build by repo convention, not host_tools:).  It cannot resolve for
    # the target, so treat it exactly like the host_tools: role: excluded by
    # default, resolved for the HOST platform with --include-host-tools.  The
    # classification uses the same build-matrix test as builder._collect_host_tools;
    # a dep whose recipe is not on the search path is left as a target dep (we
    # cannot classify it, and that preserves the previous behaviour).
    build_tool_names: set[str] = set()
    if plat != host_plat and build_names:
        search_dirs = _install_deps_search_dirs(recipe_dir, recipes_dirs, no_default_recipes)
        for name in build_names:
            dep = _find_dep_recipe(name, search_dirs)
            if dep is not None and not recipe_serves_platform(dep, plat):
                build_tool_names.add(name)

    target_names = (build_names - build_tool_names) | runtime_names
    host_names = host_tool_names | build_tool_names

    # Build tools install() may take from another config/link when this one has
    # no bundle of them: build-only deps (not also runtime) whose recipe says
    # they are run or staged, not linked (_is_build_tool_recipe).
    build_only = (build_names | host_tool_names) - runtime_names
    run_only_tools: set[str] = set()
    if build_only:
        search_dirs = _install_deps_search_dirs(recipe_dir, recipes_dirs, no_default_recipes)
        run_only_tools = {
            n for n in build_only if _is_build_tool_recipe(_find_dep_recipe(n, search_dirs))
        }

    if build_tool_names:
        excluded = (
            ""
            if include_host_tools
            else (
                f" (excluded — provided by the system/CI; pass --include-host-tools "
                f"to install them for {host_plat})"
            )
        )
        click.echo(
            f"cvcpkg: install-deps {r.name}: "
            f"{len(build_tool_names)} depends.build tool(s) have no {plat} build, "
            f"treating as host tools: {' '.join(sorted(build_tool_names))}{excluded}"
        )

    # Assemble the install passes as (components, platform, arch).  Host tools
    # resolve for the host, target deps for the target, so they are separate
    # 'install' invocations — except in a native build (host == target) where
    # they share one pass, exactly as before.  The deliverable target pass runs
    # LAST so it writes the prefix's lockfile.
    passes: list[tuple[list[str], str, str]] = []
    if include_host_tools and host_names:
        if host_plat == plat:
            target_names |= host_names
        else:
            # Host arch, not the target's: let install() detect it (--arch auto).
            passes.append((sorted(host_names), host_plat, "auto"))
    if target_names:
        passes.append((sorted(target_names), plat, arch))

    if not passes:
        click.echo(f"cvcpkg: {r.name} declares no build/runtime deps for {plat} — nothing to do.")
        return

    # Reuse the full 'install' resolution/installation path with the recipe's
    # deps as the component set.
    ctx = click.get_current_context()
    for comps, pass_plat, pass_arch in passes:
        pass_pins = tuple((n, ",".join(pins[n])) for n in comps if pins.get(n))
        click.echo(
            f"cvcpkg: install-deps {r.name} -> {len(comps)} dep(s) for {pass_plat}: "
            f"{' '.join(comps)}"
        )
        if pass_pins:
            click.echo(
                f"cvcpkg: install-deps {r.name} pins: "
                + ", ".join(f"{n} {spec}" for n, spec in pass_pins)
            )
        ctx.invoke(
            install,
            components=tuple(comps),
            from_file=None,
            prefix=prefix,
            release=release,
            platform=pass_plat,
            arch=pass_arch,
            config=config,
            link=link,
            # None -> install() still reads CVCPKG_TOKEN from the environment, so a
            # private-org dep resolves as long as the token is exported.
            token=None,
            catalog=catalog,
            catalog_revision=catalog_revision,
            source=source,
            ignore_abi=ignore_abi,
            verify_signatures=verify_signatures,
            require_signatures=require_signatures,
            fallback_to_source=fallback_to_source,
            recipes_dirs=recipes_dirs,
            no_default_recipes=no_default_recipes,
            local_mode=local_mode,
            keep_build_prefix=False,
            keep_host_tools=None,
            trust_mirror=trust_mirror,
            accept_licenses=accept_licenses,
            build_tools=tuple(sorted(run_only_tools.intersection(comps))),
            constraints=pass_pins,
        )


# ── list ────────────────────────────────────────────────────────


@cli.command("list")
@click.option(
    "--installed",
    "mode",
    flag_value="installed",
    help="Show bundles installed in the prefix (reads the lockfile).",
)
@click.option(
    "--available",
    "mode",
    flag_value="available",
    help="Show all bundles published in the catalog.",
)
@_prefix_opt
def list_cmd(mode: str | None, prefix: str) -> None:
    """List installed or available components.

    \b
    Examples:
      cvcpkg list --installed --prefix ./deps
      cvcpkg list --available
    """
    prefix_path = Path(prefix).resolve()

    if mode == "installed":
        lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
        if not lock_path.exists():
            raise click.ClickException("no lockfile found -- prefix may not be managed by cvcpkg.")
        from cvcpkg.lockfile import Lockfile

        lock = Lockfile.read(lock_path)
        if not lock.bundles:
            click.echo("cvcpkg: no bundles installed.")
        else:
            for e in lock.bundles:
                click.echo(f"  {e.name:20s} {e.version}")
        return

    if mode == "available":
        from cvcpkg.cache import default_cache_dir
        from cvcpkg.catalog import catalog_entries, fetch_catalog

        cat = fetch_catalog(cache_dir=default_cache_dir())
        entries = catalog_entries(cat)
        if not entries:
            click.echo("cvcpkg: no bundles in catalog.")
        else:
            seen: dict[str, list[str]] = {}
            for e in entries:
                seen.setdefault(e.qualified_name, []).append(e.version)
            for name in sorted(seen):
                versions = sorted(set(seen[name]))
                click.echo(f"  {name:20s} {', '.join(versions)}")
        return

    click.echo("cvcpkg: use --installed or --available.")


# ── info ────────────────────────────────────────────────────────


@cli.command()
@click.argument("component")
def info(component: str) -> None:
    """Show component details from the catalog.

    Displays the latest version, upstream version, dependencies, and
    all available versions for COMPONENT.

    \b
    Example:
      cvcpkg info grpc
    """
    from cvcpkg.cache import default_cache_dir
    from cvcpkg.catalog import catalog_entries, fetch_catalog

    cat = fetch_catalog(cache_dir=default_cache_dir())
    entries = catalog_entries(cat)
    # Support both plain "zlib" and org-qualified "myorg/zlib" lookups.
    if "/" in component:
        lookup_org, lookup_name = component.split("/", 1)
        matches = [e for e in entries if e.name == lookup_name and e.org == lookup_org]
    else:
        matches = [e for e in entries if e.name == component]
    if not matches:
        raise click.ClickException(f"component '{component}' not found in catalog.")

    from cvcpkg.semver import version_sort_key

    matches.sort(key=lambda e: version_sort_key(e.version), reverse=True)
    latest = matches[0]

    click.echo(f"Name:             {latest.qualified_name}")
    click.echo(f"Latest version:   {latest.version}")
    click.echo(f"Upstream version: {latest.upstream_version}")
    click.echo(f"Source release:   {latest.source_release}")
    if latest.required_deps:
        deps = ", ".join(
            f"{d.name}" + (f" {d.version}" if d.version else "") for d in latest.required_deps
        )
        click.echo(f"Dependencies:     {deps}")
    click.echo(
        "Available versions: "
        f"{', '.join(sorted({e.version for e in matches}, key=version_sort_key))}"
    )


# ── validate ────────────────────────────────────────────────────


@cli.command()
@click.argument("target", default="all")
@_recipes_dir_opt
@_no_default_recipes_opt
@click.option(
    "--strict-duplicates",
    is_flag=True,
    default=False,
    help="Treat a recipe name defined in more than one --recipes-dir as an error "
    "instead of a warning (later dir still wins).",
)
def validate(
    target: str,
    recipes_dirs: tuple[str, ...],
    no_default_recipes: bool,
    strict_duplicates: bool,
) -> None:
    """Validate packaging YAML files against their JSON Schemas.

    Checks recipe.yaml files for schema conformance, verifies that referenced
    build scripts and patches exist, checks the minted version is orderable
    SemVer, and checks every cross-recipe dependency resolves to a recipe (or a
    provided slot) in the merged recipe set.

    The validator and its schemas ship inside cvcpkg, so this runs from any
    repo's CI with no libcvc-deps checkout — point it at your own recipes with
    a path TARGET or --recipes-dir.

    \b
    TARGET can be:
      all               Validate everything (default)
      components        Validate components.yaml only
      recipes           Validate all recipes on the search path
      recipes/<name>    Validate a single recipe by name
      <path>            A recipe dir (has recipe.yaml) or a recipes/ dir

    \b
    The recipe search path is the default (bundled/discovered) recipes plus any
    --recipes-dir overlays (later wins); --no-default-recipes drops the default
    so only the given dirs are used.  Cross-recipe dependency checks run over the
    merged set, so a downstream recipe's deps on this repo's packages resolve as
    long as the default (or an overlay) provides them.

    \b
    A recipe name defined in more than one --recipes-dir warns (later dir wins);
    --strict-duplicates makes that shadowing a hard error instead.

    \b
    Examples:
      cvcpkg validate
      cvcpkg validate recipes/grpc
      cvcpkg validate ./cvcpkg/recipes/libcvc
      cvcpkg validate --recipes-dir cvcpkg/recipes --recipes-dir ../shared/recipes
    """
    from cvcpkg import validation

    errors = validation.run(
        target,
        extra_dirs=recipes_dirs,
        no_default=no_default_recipes,
        strict_duplicates=strict_duplicates,
    )
    ret = validation.report(errors)
    if ret != 0:
        raise SystemExit(ret)


# ── verify ──────────────────────────────────────────────────────


def _locate_bundle_manifest(prefix_path: Path, name: str) -> Path | None:
    """Return the path to *name*'s manifest.yaml in an installed prefix, if any.

    Bundles stage their manifest under a subdirectory named for the bundle
    (``share/libcvc-deps/<name>/manifest.yaml``) precisely so that
    co-installed bundles cannot clobber each other's manifest when
    extraction merges into a shared prefix.  Bundles published before that
    layout landed staged it flat at ``share/libcvc-deps/manifest.yaml``
    instead, which a blind-merge install overwrites with whichever bundle
    extracted last.  The flat path is checked as a fallback, but only
    trusted when the manifest's own ``bundle.name`` actually matches *name*
    -- otherwise it is silently some other package's leftover, and reporting
    it as *name*'s manifest would be a false positive, not a fix.  This does
    not validate the manifest beyond that identity check -- callers that
    need a fully parsed, schema-valid manifest still parse it themselves.
    """
    import yaml

    meta_dir = prefix_path / "share" / "libcvc-deps"

    per_name = meta_dir / name / "manifest.yaml"
    if per_name.is_file():
        return per_name

    flat = meta_dir / "manifest.yaml"
    if flat.is_file():
        try:
            data = yaml.safe_load(flat.read_text())
        except (OSError, yaml.YAMLError):
            return None
        if isinstance(data, dict) and data.get("bundle", {}).get("name") == name:
            return flat
    return None


def _missing_payload_files(pkg: InstalledPackage, platform: str, prefix_path: Path) -> list[str]:
    """Prefix-relative payload paths the archive shipped but that are now gone.

    The authoritative file list is the bundle's archive member list (populated
    by ``load_installed``/``fetch_removal_archive`` from the cached archive).
    When no archive is cached the member list is unknown and this returns ``[]``
    -- the caller falls back to the manifest-presence check alone rather than
    triggering a download from a verify/repair diagnosis.  Each member is mapped
    through ``effective_path`` so a Windows-relocated payload is looked for where
    install actually put it, and a broken symlink still counts as present (the
    file exists as far as the prefix is concerned).
    """
    from cvcpkg.uninstaller import effective_path

    missing: list[str] = []
    for member in pkg.files:
        mapped = effective_path(member, platform)
        p = prefix_path / mapped
        if not (p.exists() or p.is_symlink()):
            missing.append(mapped)
    return missing


@cli.command()
@_prefix_opt
def verify(prefix: str) -> None:
    """Verify prefix integrity against the lockfile.

    Checks that every bundle recorded in the lockfile has a matching
    manifest.yaml in the prefix with the correct version, and that every
    payload file the bundle's archive shipped is still present.  Use this
    after install to confirm nothing is missing or corrupted.

    \b
    Example:
      cvcpkg verify --prefix ./deps
    """
    prefix_path = Path(prefix).resolve()
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    if not lock_path.exists():
        raise click.ClickException(f"no lockfile at {lock_path}")

    from cvcpkg import uninstaller
    from cvcpkg.cache import default_cache_dir
    from cvcpkg.lockfile import Lockfile
    from cvcpkg.manifest import BundleManifest

    lock = Lockfile.read(lock_path)
    click.echo(f"cvcpkg: verifying prefix {prefix_path} ({len(lock.bundles)} bundle(s)) ...")

    # Load each bundle's cached-archive file list so a deleted payload file is
    # caught, not just a missing/mismatched manifest.  Local recipes are only a
    # fallback dep source; their absence must not fail the command.
    cache_dir = default_cache_dir()
    try:
        rdirs: list[Path] | None = _resolve_recipes_dirs((), no_default=False)
    except click.ClickException:
        rdirs = None
    packages = uninstaller.load_installed(lock, cache_dir, recipe_dirs=rdirs)

    ok = True
    for entry in lock.bundles:
        manifest_path = _locate_bundle_manifest(prefix_path, entry.name)
        if manifest_path is None:
            click.echo(f"  MISSING  {entry.name} -- no manifest.yaml")
            ok = False
            continue
        manifest = BundleManifest.from_yaml(str(manifest_path))
        if manifest.version != entry.version:
            click.echo(
                f"  MISMATCH {entry.name}: lockfile says {entry.version}, "
                f"manifest says {manifest.version}"
            )
            ok = False
            continue
        missing = _missing_payload_files(packages[entry.name], lock.platform, prefix_path)
        if missing:
            shown = ", ".join(missing[:3]) + (" ..." if len(missing) > 3 else "")
            click.echo(f"  BROKEN   {entry.name}: {len(missing)} payload file(s) missing: {shown}")
            ok = False
        else:
            click.echo(f"  OK       {entry.name} == {entry.version}")

    if ok:
        click.echo("cvcpkg: prefix verified.")
    else:
        click.echo(
            f"cvcpkg: hint — run 'cvcpkg repair --prefix {prefix_path}' to restore broken bundles.",
            err=True,
        )
        raise click.ClickException("verification found issues.")


# ── lock ────────────────────────────────────────────────────────


@cli.command()
def lock() -> None:
    """Write or refresh the lockfile.

    The lockfile is written automatically by 'cvcpkg install'.
    This command is a convenience reminder.
    """
    click.echo("cvcpkg: lockfile is written automatically by 'cvcpkg install'.")
    click.echo("cvcpkg: to re-lock, run 'cvcpkg install --from <requirements>'.")


# ── sync ────────────────────────────────────────────────────────


def _lock_entry_to_catalog(entry: LockEntry, lock: Lockfile) -> CatalogEntry:
    """Reconstruct a CatalogEntry from a lockfile entry + prefix metadata.

    ``sync``/``repair`` re-download the exact bundle the lockfile pins, so the
    per-variant fields come from the prefix's ``lock`` (platform/arch/config/
    link) and the per-bundle fields from ``entry``.  ``cvc_revision`` is only
    used for catalog ordering, which is irrelevant here, so it is fixed at 1.
    """
    from cvcpkg.manifest import CatalogEntry

    return CatalogEntry(
        name=entry.name,
        version=entry.version,
        upstream_version=entry.upstream_version,
        cvc_revision=1,
        platform=lock.platform,
        arch=lock.arch,
        build_type=lock.config,
        link=lock.link,
        sha256=entry.sha256,
        size_bytes=entry.size_bytes,
        archive_url=entry.archive_url,
        source_release=entry.source_release,
    )


@cli.command()
@_prefix_opt
def sync(prefix: str) -> None:
    """Ensure prefix matches lockfile.

    Re-downloads and extracts any bundles that are recorded in the
    lockfile but missing from the prefix.  Useful after a clean
    checkout or if the prefix was partially deleted.

    \b
    Example:
      cvcpkg sync --prefix ./deps
    """
    prefix_path = Path(prefix).resolve()
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    if not lock_path.exists():
        raise click.ClickException(f"no lockfile at {lock_path}")

    from cvcpkg.cache import default_cache_dir
    from cvcpkg.installer import install_entry
    from cvcpkg.lockfile import Lockfile

    lock = Lockfile.read(lock_path)
    cache_dir = default_cache_dir()
    installed = 0

    # Fetch mirror list for failover downloads.
    server_url = os.environ.get("CVCPKG_SERVER_URL", "")
    mirror_urls: list[str] = []
    if server_url:
        mirror_urls = _fetch_mirror_urls(server_url, os.environ.get("CVCPKG_TOKEN"))

    for entry in lock.bundles:
        if _locate_bundle_manifest(prefix_path, entry.name) is not None:
            continue
        if not entry.archive_url:
            raise click.ClickException(f"cannot sync {entry.name} -- no archive_url in lockfile.")
        cat_entry = _lock_entry_to_catalog(entry, lock)
        # Inject mirror download URLs as fallbacks.
        if mirror_urls and cat_entry.archive_url:
            fname = cat_entry.archive_url.rsplit("/", 1)[-1]
            for murl in mirror_urls:
                fallback = f"{murl.rstrip('/')}/v1/mirror/download/{fname}"
                if fallback not in cat_entry.mirror_urls:
                    cat_entry.mirror_urls.append(fallback)
        click.echo(f"cvcpkg: syncing {entry.name} {entry.version} ...")
        install_entry(cat_entry, prefix_path, cache_dir, target_platform=lock.platform)
        installed += 1

    if installed:
        click.echo(f"cvcpkg: synced {installed} bundle(s).")
    else:
        click.echo("cvcpkg: prefix is in sync.")


# ── repair ──────────────────────────────────────────────────────


def _diagnose_bundle(
    pkg: InstalledPackage,
    lock: Lockfile,
    prefix_path: Path,
    cache_dir: Path,
    force: bool,
) -> tuple[str, str]:
    """Classify one installed bundle as ``ok`` / ``broken`` / ``unrepairable``.

    Returns ``(status, reason)``.  Detection is layered:

    - A source-built bundle has no archive to restore from -> ``unrepairable``.
    - ``--force`` treats every other targeted bundle as ``broken``.
    - level 1: the bundle's manifest is gone from the prefix.
    - level 2: a payload file the archive shipped is missing from the prefix.
      The authoritative member list comes from the cached archive; if it was
      evicted, ``fetch_removal_archive`` re-downloads it (sha-verified) first.
    - level 3: the cached archive itself is corrupt (re-hash != lockfile sha256),
      so it is evicted here and re-downloaded when the bundle is reinstalled.
    """
    from cvcpkg import cache as cache_mod
    from cvcpkg import uninstaller

    entry = pkg.entry
    if pkg.source_built or not entry.archive_url:
        return "unrepairable", "built from source (no archive to restore from)"

    if force:
        return "broken", "forced reinstall"

    if _locate_bundle_manifest(prefix_path, pkg.name) is None:
        return "broken", "manifest missing"

    # level 2 — need the authoritative member list; fetch the archive if evicted.
    if pkg.archive is None:
        uninstaller.fetch_removal_archive(pkg, lock, cache_dir)
    missing = _missing_payload_files(pkg, lock.platform, prefix_path)
    if missing:
        return "broken", f"missing payload file {missing[0]}"

    # level 3 — corruption of the cached archive.
    if pkg.archive is not None and entry.sha256:
        if cache_mod.file_sha256(pkg.archive) != entry.sha256:
            try:
                pkg.archive.unlink()
            except OSError:
                pass
            pkg.archive = None
            return "broken", "cached archive corrupt"

    return "ok", ""


@cli.command()
@click.argument("components", nargs=-1)
@_prefix_opt
@click.option(
    "--all",
    "all_bundles",
    is_flag=True,
    help="Repair every bundle in the prefix (also the default when no " "COMPONENTS are named).",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be repaired without downloading or changing anything.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Re-download and reinstall every targeted bundle even if it looks healthy.",
)
@click.option(
    "--verify-signatures/--no-verify-signatures",
    default=False,
    help="Verify Ed25519 signatures on re-downloaded archives when present.",
)
@click.option(
    "--require-signatures",
    is_flag=True,
    default=False,
    help="Require a valid signature on every re-downloaded archive.  Implies "
    "--verify-signatures.",
)
def repair(
    components: tuple[str, ...],
    prefix: str,
    all_bundles: bool,
    dry_run: bool,
    force: bool,
    verify_signatures: bool,
    require_signatures: bool,
) -> None:
    """Restore broken bundles in an installed prefix.

    Detects bundles whose files have gone missing (a deleted manifest, a
    deleted payload library, or a corrupted download cache) and re-downloads
    and re-extracts them from the archive the lockfile pins — so a prefix
    damaged after install is brought back to the locked state without
    recreating it from scratch.  Restrict to specific COMPONENTS by naming
    them; otherwise (or with --all) every installed bundle is checked.

    A bundle built from source has no archive to restore from and is reported
    as unrepairable rather than failing the command.  The lockfile is never
    rewritten: repair restores the prefix to what the lockfile already records.

    \b
    Examples:
      cvcpkg verify --prefix ./deps      # find what is broken
      cvcpkg repair --prefix ./deps      # restore everything broken
      cvcpkg repair zlib --prefix ./deps # restore just this bundle
      cvcpkg repair --prefix ./deps --dry-run   # preview
    """
    from cvcpkg import installer, uninstaller
    from cvcpkg.cache import default_cache_dir
    from cvcpkg.lockfile import Lockfile

    prefix_path = Path(prefix).resolve()
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    if not lock_path.exists():
        raise click.ClickException(f"no lockfile at {lock_path}")
    lock = Lockfile.read(lock_path)

    installed_names = {b.name for b in lock.bundles}
    if components:
        wanted = {c.split("==")[0] for c in components}
        unknown = wanted - installed_names
        if unknown:
            raise click.ClickException(
                f"not installed in this prefix: {', '.join(sorted(unknown))}"
            )
    else:
        wanted = None
    if all_bundles or wanted is None:
        targeted = [b.name for b in lock.bundles]
    else:
        targeted = [b.name for b in lock.bundles if b.name in wanted]

    # Local recipes are only a fallback dep source (like uninstall); their
    # absence must not fail the command.
    try:
        rdirs: list[Path] | None = _resolve_recipes_dirs((), no_default=False)
    except click.ClickException:
        rdirs = None

    cache_dir = default_cache_dir()

    # Fetch mirror list for failover downloads.
    server_url = os.environ.get("CVCPKG_SERVER_URL", "")
    mirror_urls: list[str] = []
    if server_url:
        mirror_urls = _fetch_mirror_urls(server_url, os.environ.get("CVCPKG_TOKEN"))

    packages = uninstaller.load_installed(lock, cache_dir, recipe_dirs=rdirs)

    click.echo(f"cvcpkg: checking prefix {prefix_path} ({len(targeted)} bundle(s)) ...")
    statuses: dict[str, tuple[str, str]] = {}
    for name in targeted:
        statuses[name] = _diagnose_bundle(packages[name], lock, prefix_path, cache_dir, force)
        status, reason = statuses[name]
        if status == "ok":
            click.echo(f"  OK       {name}")
        elif status == "unrepairable":
            click.echo(f"  SKIP     {name} -- {reason}")
        else:
            click.echo(f"  BROKEN   {name} -- {reason}")

    broken = [n for n in targeted if statuses[n][0] == "broken"]
    if not broken:
        click.echo("cvcpkg: nothing to repair.")
        return

    if dry_run:
        click.echo(
            f"cvcpkg: dry run — {len(broken)} bundle(s) would be repaired: " + ", ".join(broken)
        )
        return

    repaired = 0
    for name in broken:
        pkg = packages[name]
        # The archive is the file list AND the payload source; fetch if evicted.
        if pkg.archive is None:
            click.echo(f"cvcpkg: fetching archive for {name} {pkg.entry.version} ...")
        uninstaller.fetch_removal_archive(pkg, lock, cache_dir)

        # Remove only this bundle's own files, protecting paths (and the
        # share/libcvc-deps/ metadata slot) that a surviving package also owns.
        removal = {name: pkg}
        kept = {n: p for n, p in packages.items() if n != name}
        plan = uninstaller.plan_removal(removal, kept, lock.platform)
        click.echo(f"cvcpkg: repairing {name} {pkg.entry.version} ...")
        uninstaller.execute_removal(prefix_path, plan.remove[name])

        cat_entry = _lock_entry_to_catalog(pkg.entry, lock)
        # Inject mirror download URLs as fallbacks.
        if mirror_urls and cat_entry.archive_url:
            fname = cat_entry.archive_url.rsplit("/", 1)[-1]
            for murl in mirror_urls:
                fallback = f"{murl.rstrip('/')}/v1/mirror/download/{fname}"
                if fallback not in cat_entry.mirror_urls:
                    cat_entry.mirror_urls.append(fallback)
        installer.install_entry(
            cat_entry,
            prefix_path,
            cache_dir,
            verify_signatures=verify_signatures or require_signatures,
            require_signatures=require_signatures,
            target_platform=lock.platform,
        )
        repaired += 1

    click.echo(f"cvcpkg: repaired {repaired} bundle(s).")

    # Final pass: re-classify every targeted bundle against a fresh view of
    # the prefix, not only the ones repaired -- reinstalling one bundle can
    # break a sibling (a legacy flat manifest overwritten), and that must not
    # be reported as a successful repair.
    fresh = uninstaller.load_installed(lock, cache_dir, recipe_dirs=rdirs)
    still_broken = [
        n
        for n in targeted
        if statuses[n][0] != "unrepairable"
        and _diagnose_bundle(fresh[n], lock, prefix_path, cache_dir, force=False)[0] == "broken"
    ]
    if still_broken:
        raise click.ClickException(f"repair could not restore: {', '.join(still_broken)}")


# ── upgrade ─────────────────────────────────────────────────────


def _version_is_newer(new_ver: str, old_ver: str) -> bool:
    """Return True if *new_ver* is a newer cvcpkg version than *old_ver*.

    Uses the canonical ``version_sort_key`` so a newer ``+cvc.N`` rebuild of the
    same upstream version counts as newer, ordering matches the resolver and
    server, and unparseable versions never raise.  The key is a total order, so
    this is antisymmetric: an unorderable/older pair means "not newer" and
    ``cvcpkg upgrade`` never proposes a downgrade (openssh 10.4p1 -> 9.9p1).
    """
    from cvcpkg.semver import version_sort_key

    return version_sort_key(new_ver) > version_sort_key(old_ver)


@cli.command("upgrade")
@click.argument("components", nargs=-1)
@_prefix_opt
@click.option(
    "--catalog",
    metavar="URL",
    help="Override catalog URL or path to a local catalog YAML file.",
)
@click.option(
    "--source",
    type=click.Choice(["auto", "server", "github"], case_sensitive=False),
    default="auto",
    help="Catalog source strategy (see `cvcpkg install`).",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be upgraded without downloading or changing anything.",
)
@click.option(
    "--verify-signatures/--no-verify-signatures",
    default=False,
    help="Verify Ed25519 signatures on downloaded archives when present.",
)
@click.option(
    "--require-signatures",
    is_flag=True,
    default=False,
    help="Require a valid signature on every upgraded archive.  Implies --verify-signatures.",
)
def upgrade(
    components: tuple[str, ...],
    prefix: str,
    catalog: str | None,
    source: str,
    dry_run: bool,
    verify_signatures: bool,
    require_signatures: bool,
) -> None:
    """Upgrade installed components to newer catalog versions, in place.

    Reads the prefix lockfile, checks the catalog for newer versions of the
    installed components (matching the prefix's platform/arch/config/link),
    and re-installs the ones with a newer version available.  Restrict to
    specific COMPONENTS by naming them; otherwise every installed component
    is considered.

    \b
    Examples:
      cvcpkg upgrade --prefix ./deps                 # upgrade everything
      cvcpkg upgrade zlib boost --prefix ./deps      # only these
      cvcpkg upgrade --prefix ./deps --dry-run       # preview
    """
    from cvcpkg.cache import default_cache_dir
    from cvcpkg.catalog import catalog_entries, fetch_catalog, load_catalog_from_file
    from cvcpkg.installer import install_entry
    from cvcpkg.lockfile import LockEntry, Lockfile
    from cvcpkg.resolver import _sort_candidates

    prefix_path = Path(prefix).resolve()
    lock_path = prefix_path / "share" / "libcvc-deps" / "lockfile.yaml"
    if not lock_path.exists():
        raise click.ClickException(f"no lockfile at {lock_path} — nothing installed to upgrade")
    lock = Lockfile.read(lock_path)
    if not lock.bundles:
        click.echo("cvcpkg: lockfile is empty, nothing to upgrade.")
        return

    catalog_url = catalog or ""
    if catalog_url and Path(catalog_url).is_file():
        cat = load_catalog_from_file(catalog_url)
    else:
        cat = fetch_catalog(catalog_url, cache_dir=default_cache_dir())

    entries = catalog_entries(
        cat,
        platform=lock.platform,
        arch=lock.arch,
        build_type=lock.config,
        link=lock.link,
    )
    by_name: dict[str, list] = {}
    for e in entries:
        by_name.setdefault(e.name, []).append(e)

    wanted = {c.split("==")[0] for c in components} if components else None
    if wanted:
        unknown = wanted - {b.name for b in lock.bundles}
        if unknown:
            raise click.ClickException(
                f"not installed in this prefix: {', '.join(sorted(unknown))}"
            )

    # Build the upgrade plan: (LockEntry, newest CatalogEntry).
    plan: list[tuple[LockEntry, object]] = []
    for b in lock.bundles:
        if wanted and b.name not in wanted:
            continue
        cands = by_name.get(b.name, [])
        if not cands:
            continue
        newest = _sort_candidates(cands, "")[0]
        if _version_is_newer(newest.version, b.version):
            plan.append((b, newest))

    if not plan:
        click.echo("cvcpkg: everything is up to date.")
        return

    click.echo(f"cvcpkg: {len(plan)} upgrade(s) available for {prefix_path}:")
    for b, new in plan:
        click.echo(f"  {b.name}: {b.version} -> {new.version}")

    if dry_run:
        click.echo("cvcpkg: dry run — no changes made.")
        return

    cache_dir = default_cache_dir()
    server_url = os.environ.get("CVCPKG_SERVER_URL", "")
    mirror_urls: list[str] = []
    if server_url:
        mirror_urls = _fetch_mirror_urls(server_url, os.environ.get("CVCPKG_TOKEN"))

    by_lock_name = {b.name: b for b in lock.bundles}
    upgraded = 0
    for b, new in plan:
        if mirror_urls and new.archive_url:
            fname = new.archive_url.rsplit("/", 1)[-1]
            for murl in mirror_urls:
                fallback = f"{murl.rstrip('/')}/v1/mirror/download/{fname}"
                if fallback not in new.mirror_urls:
                    new.mirror_urls.append(fallback)
        click.echo(f"cvcpkg: upgrading {b.name} {b.version} -> {new.version} ...")
        install_entry(
            new,
            prefix_path,
            cache_dir,
            verify_signatures=verify_signatures or require_signatures,
            require_signatures=require_signatures,
            target_platform=lock.platform,
        )
        by_lock_name[b.name] = LockEntry(
            name=new.name,
            version=new.version,
            upstream_version=new.upstream_version,
            source_release=new.source_release,
            sha256=new.sha256,
            size_bytes=new.size_bytes,
            archive_url=new.archive_url,
        )
        upgraded += 1

    lock.bundles = list(by_lock_name.values())
    lock.catalog_revision = cat.get("revision", lock.catalog_revision)
    lock.write(lock_path)
    click.echo(f"cvcpkg: upgraded {upgraded} component(s); lockfile updated.")
