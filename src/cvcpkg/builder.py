# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Recipe builder and packager for cvcpkg.

Implements the ``cvcpkg build`` and ``cvcpkg pack`` workflow described
in §7.4-7.5 of the split-distribution roadmap.
"""

from __future__ import annotations

import hashlib
import os
import platform as _platform_module
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

import yaml

from cvcpkg import baked_paths as _baked_paths
from cvcpkg import linkage as _linkage
from cvcpkg import proctree
from cvcpkg._archive import materialize_symlinks
from cvcpkg.errors import CvcpkgError
from cvcpkg.heartbeat import unwatch, watch, watched
from cvcpkg.platform import (
    _ARCHIVE_EXT,
    NEUTRAL_BUILD_VARIANT,
    NEUTRAL_CONFIG,
    default_archive_format,
    detect_arch,
    detect_platform,
    is_static_only_platform,
    lib_path_var,
    platform_family,
    platform_in,
    variant_for,
)

# ── Errors ──────────────────────────────────────────────────────


class RecipeError(CvcpkgError):
    """Problem loading or validating a recipe."""


class BuildError(CvcpkgError):
    """Build script exited with a non-zero status."""


class PackError(CvcpkgError):
    """Packaging stage failed (staging, manifest, or archiving)."""


class NotRedistributableError(PackError):
    """The recipe declares ``redistributable: false``; it is never packed."""


@dataclass
class BuildFailure:
    """Record of a recipe that failed during ``build_all``."""

    recipe_name: str
    error: Exception
    skipped: bool = False  # True if skipped due to a failed dependency


class BuildAllResult(list):
    """List of ``BuildContext`` with an attached ``failures`` list."""

    failures: list[BuildFailure]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.failures: list[BuildFailure] = []


def qualified_name(name: str, org: str = "") -> str:
    """Return ``org/name`` for org-scoped packages, plain ``name`` otherwise."""
    return f"{org}/{name}" if org else name


# ── Data model ──────────────────────────────────────────────────


@dataclass
class SourceSpec:
    """Parsed ``source:`` block from recipe.yaml."""

    type: str  # tarball | git | vcpkg | brew | apt | vendored | prebuilt | none |
    #            python_wheel | python_sdist
    url: str = ""
    mirror: str = ""
    sha256: str = ""
    path: str = ""
    port: str = ""
    triplet: str = ""
    baseline: str = ""
    strip_components: int = 1
    base_url: str = ""
    artifacts: dict[str, Any] = field(default_factory=dict)
    # ── git sources ──
    # A tag is a MUTABLE ref, so it is never sufficient on its own: the recipe
    # pins the 40-hex commit and the fetch verifies HEAD against it.
    commit: str = ""
    # none | shallow | recursive.  Accepts the legacy booleans the schema used
    # to allow, where true meant "recursive".
    submodules: str = "none"
    # Optional path -> 40-hex map.  The superproject's gitlinks already pin
    # every submodule, so this is not what makes the build reproducible; it
    # exists so that a submodule moving shows up as a reviewable diff in the
    # recipe rather than silently riding in on a superproject bump.
    submodule_pins: dict[str, str] = field(default_factory=dict)
    # Clone depth; 0 means a full clone (needed by recipes whose build reads
    # git history, e.g. to derive a version).
    depth: int = 1
    # ── package sources ──
    # The source recipe whose staged tree (src/<package>/, see
    # docs/source-recipes.md) this recipe builds from instead of downloading.
    package: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> SourceSpec:
        return cls(
            type=d["type"],
            url=d.get("url", ""),
            mirror=d.get("mirror", ""),
            sha256=d.get("sha256", ""),
            path=d.get("path", ""),
            port=d.get("port", ""),
            triplet=d.get("triplet", ""),
            baseline=d.get("baseline", ""),
            strip_components=d.get("strip_components", 1),
            base_url=d.get("base_url", ""),
            artifacts=d.get("artifacts", {}) or {},
            commit=d.get("commit", ""),
            submodules=_normalize_submodules(d.get("submodules")),
            submodule_pins=dict(d.get("submodule_pins", {}) or {}),
            depth=int(d.get("depth", 1)),
            package=d.get("package", ""),
        )


def _normalize_submodules(value: Any) -> str:
    """Coerce a ``source.submodules`` value to ``none``/``shallow``/``recursive``.

    The schema originally typed this as a plain boolean, so accept that form
    too rather than breaking a recipe that used it: ``true`` is ``recursive``
    (the only useful meaning of "yes" for a nested project like Mitsuba) and
    ``false`` is ``none``.
    """
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "recursive" if value else "none"
    text = str(value).strip().lower()
    if text not in ("none", "shallow", "recursive"):
        raise RecipeError(f"source.submodules must be one of none/shallow/recursive, got {value!r}")
    return text


@dataclass
class PythonSpec:
    """Parsed ``python:`` block from recipe.yaml (Phase 7).

    Declares which cvcpkg interpreter a wheel/sdist recipe targets.  The
    ``abi`` is the CPython ABI tag the artifact is built for (``cp311`` …
    ``cp313t``); a trailing ``t`` marks the free-threaded (no-GIL) ABI.
    """

    interpreter: str = ""  # cvcpkg recipe name, e.g. "python313t"
    abi: str = ""  # wheel ABI tag, e.g. "cp313t", or "abi3"
    manylinux_min: str = ""  # e.g. "manylinux_2_28"
    build_isolation: bool = False
    build_requires: list[str] = field(default_factory=list)

    @property
    def stable_abi(self) -> bool:
        """True for a stable-ABI (``abi3``) wheel.

        One abi3 wheel serves every interpreter from ``interpreter`` upwards,
        so such a package collapses the matrix to a single column instead of
        one recipe per interpreter.
        """
        return self.abi == "abi3"

    @property
    def free_threaded(self) -> bool:
        """True for the GIL-disabled ABI (``cp313t``), which we test at -X gil=0.

        Never true for abi3: the 3.13 free-threaded build does not implement
        the stable ABI, so a stable-ABI wheel cannot cover cp313t.
        """
        return self.abi.endswith("t")

    @property
    def version_tag(self) -> str:
        """``cp313t`` -> ``3.13``: the X.Y the interpreter reports.

        Empty for abi3, which pins no single version by construction.
        """
        if self.stable_abi:
            return ""
        digits = "".join(c for c in self.abi if c.isdigit())
        if len(digits) < 3:
            return ""
        return f"{digits[0]}.{digits[1:]}"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> PythonSpec:
        return cls(
            interpreter=d.get("interpreter", ""),
            abi=d.get("abi", ""),
            manylinux_min=d.get("manylinux_min", ""),
            build_isolation=bool(d.get("build_isolation", False)),
            build_requires=list(d.get("build_requires", []) or []),
        )


@dataclass
class MatrixEntry:
    """One entry from ``build.matrix[]``."""

    platform: str
    script: str
    env: dict[str, str] = field(default_factory=dict)
    host_platform: str | None = None
    # Host arches this entry builds on (None: any).  See _arch_reason.
    arch: list[str] | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> MatrixEntry:
        return cls(
            platform=d["platform"],
            script=d["script"],
            env=d.get("env", {}),
            host_platform=d.get("host_platform"),
            arch=list(d["arch"]) if d.get("arch") else None,
        )


@dataclass
class LicenseAcceptance:
    """Parsed ``license_acceptance:`` block: a vendor license the user must
    accept before cvcpkg builds the recipe on their machine (see
    cvcpkg.installer.require_license_acceptance)."""

    urls: list[str]
    env: str
    title: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> LicenseAcceptance:
        return cls(
            urls=[str(u) for u in d.get("urls", []) or []],
            env=str(d.get("env", "")),
            title=str(d.get("title", "")),
        )


@dataclass
class Recipe:
    """Parsed recipe.yaml."""

    name: str
    upstream_version: str
    cvc_revision: int
    source: SourceSpec
    patches: list[str]
    build_matrix: list[MatrixEntry]
    package_files: list[str | dict[str, Any]]
    test_script: str | None
    raw: dict[str, Any]  # full parsed YAML for manifest generation
    recipe_dir: Path
    tags: list[str] = field(default_factory=list)
    kind: str = ""  # e.g. data, media, config, iso, image -- downstream hints
    # NOTE: "image" is not just a hint -- pack_recipe enforces the
    # share/<name>/ layout and a schema-valid image.yaml for it.
    archive_format: str | None = None  # tar.gz|tar.xz|tar.bz2|zip; None = per-platform default
    # package.linkage_allow: absolute path prefixes, and @rpath/ or bare library
    # name prefixes, the relocatability gate accepts in this bundle's binaries
    # (see check_relocatable).
    linkage_allow: list[str] = field(default_factory=list)
    # package.keep_unmodified: globs, relative to the install tree, naming
    # files the post-build relocation passes leave exactly as the build script
    # staged them (see _kept_unmodified).
    keep_unmodified: list[str] = field(default_factory=list)
    # package.baked_path_allow: glob (relative to the install tree) -> reason,
    # naming files whose build paths were reviewed as harmless (see
    # check_baked_paths).
    baked_path_allow: dict[str, str] = field(default_factory=dict)
    # package.license_files: globs, relative to the source root, naming the
    # upstream licence texts when they are not at the top of the tree (see
    # collect_licenses).
    license_files: list[str] = field(default_factory=list)
    cross_toolchain_targets: list[str] = field(default_factory=list)
    cross_toolchain_env: dict[str, str] = field(default_factory=dict)
    conflicts: list[str] = field(default_factory=list)
    # Virtual slots this package fills.  Every provider of a slot is mutually
    # exclusive with every other, so a group of n alternatives needs n
    # declarations instead of n*(n-1) pairwise `conflicts` entries — and cannot
    # be declared asymmetrically.
    provides: list[str] = field(default_factory=list)
    # Host capabilities that must ALL be present for this package to be
    # selectable by the resolver (e.g. ``[cuda]``).  Empty = universal.
    requires_capabilities: list[str] = field(default_factory=list)
    # Raw ``test.vm`` block (see cvcpkg.vmtest).  Held unparsed so the builder
    # never imports the hypervisor machinery for the ~all recipes without one.
    #
    # NOTE this is deliberately NOT folded into requires_capabilities above:
    # that key gates whether the resolver will SELECT the package, and an image
    # must stay installable on a host with no hypervisor.  test.vm carries its
    # own capability gate, which controls only whether the test runs.
    vm_test: dict[str, Any] | None = None
    python: PythonSpec | None = None
    # False for a payload whose license forbids publishing the built tree (the
    # NVIDIA CUDA toolkit).  Built only where it is installed; never packed.
    # See ensure_redistributable.
    redistributable: bool = True
    # A vendor license cvcpkg must get the user's explicit yes to before it
    # builds this recipe (Microsoft's for `msvc`).  None = no gate.
    license_acceptance: LicenseAcceptance | None = None

    @property
    def full_version(self) -> str:
        return f"{self.upstream_version}+cvc.{self.cvc_revision}"

    @property
    def variant_neutral(self) -> bool:
        """True when every bundle of this recipe is published as none/none.

        A recipe with an ``any`` entry -- including the ``windows`` bundle of a
        pure-Python column -- see :func:`cvcpkg.platform.variant_neutral_matrix`.
        """
        from cvcpkg.platform import variant_neutral_matrix

        return variant_neutral_matrix([m.platform for m in self.build_matrix])

    @property
    def not_redistributable_reason(self) -> str:
        """Why this recipe is never packed, for refusals and skip messages."""
        return (
            f"{self.name} is not redistributable (redistributable: false in its "
            f"recipe.yaml): its license does not allow publishing the built tree, "
            f"so cvcpkg never packs or publishes it. `cvcpkg install {self.name}` "
            f"builds it from the recipe on the installing machine instead."
        )

    @classmethod
    def load(cls, recipe_dir: Path) -> Recipe:
        """Load and parse a recipe from a directory."""
        recipe_yaml = recipe_dir / "recipe.yaml"
        if not recipe_yaml.is_file():
            raise RecipeError(f"recipe.yaml not found in {recipe_dir}")

        with open(recipe_yaml, encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        recipe_block = raw.get("recipe", {})
        source_block = raw.get("source", {})
        build_block = raw.get("build", {})
        package_block = raw.get("package", {})
        test_block = raw.get("test", {})

        ct_block = raw.get("cross_toolchain", {})
        python_block = raw.get("python", {})

        return cls(
            name=recipe_block.get("name", recipe_dir.name),
            upstream_version=str(recipe_block.get("upstream_version", "0.0.0")),
            cvc_revision=int(recipe_block.get("cvc_revision", 1)),
            source=SourceSpec.from_dict(source_block),
            patches=raw.get("patches", []) or [],
            build_matrix=[MatrixEntry.from_dict(m) for m in build_block.get("matrix", [])],
            package_files=package_block.get("files", []),
            test_script=test_block.get("script") if test_block else None,
            vm_test=(test_block.get("vm") or None) if test_block else None,
            raw=raw,
            recipe_dir=recipe_dir.resolve(),
            tags=recipe_block.get("tags", []) or [],
            kind=recipe_block.get("kind", ""),
            archive_format=package_block.get("archive_format") or None,
            linkage_allow=package_block.get("linkage_allow", []) or [],
            keep_unmodified=package_block.get("keep_unmodified", []) or [],
            baked_path_allow={
                e["path"]: e["reason"] for e in package_block.get("baked_path_allow", []) or []
            },
            license_files=package_block.get("license_files", []) or [],
            cross_toolchain_targets=ct_block.get("target_platforms", []) or [],
            cross_toolchain_env=ct_block.get("env", {}) or {},
            conflicts=raw.get("conflicts", []) or [],
            provides=raw.get("provides", []) or [],
            requires_capabilities=raw.get("requires_capabilities", []) or [],
            python=PythonSpec.from_dict(python_block) if python_block else None,
            redistributable=raw.get("redistributable", True) is not False,
            license_acceptance=(
                LicenseAcceptance.from_dict(raw["license_acceptance"])
                if raw.get("license_acceptance")
                else None
            ),
        )


# ── Licence texts ───────────────────────────────────────────────

# A file at the top of a source tree whose name says it is a licence.  Matches
# LICENSE, LICENCE.md, COPYING, COPYING.LESSERv3, COPYINGv2 (gmp), COPYRIGHT,
# NOTICE, NOTICE.txt, UNLICENSE, LICENSE_1_0.txt (Boost), LICENSE-APACHE.
_LICENSE_NAME = re.compile(
    r"^(licen[cs]e|copying|copyright|notice|unlicense)([._-].*|v\d.*)?$", re.I
)


def license_dir(install_dir: Path, name: str) -> Path:
    """Where a bundle carries its upstream licence texts: share/licenses/<name>/."""
    return install_dir / "share" / "licenses" / name


def _license_sources(recipe: Recipe, src: Path) -> list[tuple[Path, str]]:
    """The licence texts in source tree *src*, each with its name in share/licenses/<name>/.

    ``package.license_files`` globs when the recipe has them (an entry that
    matches nothing is a :class:`BuildError`); otherwise every top-level file
    whose name says licence (see :data:`_LICENSE_NAME`), plus a REUSE-style
    ``LICENSES/`` directory.  Files keep their names; two matches with the
    same name, from different directories, keep their relative path with ``/``
    spelled ``_``.
    """
    found: list[Path] = []
    if recipe.license_files:
        for pattern in recipe.license_files:
            matches = sorted(p for p in src.glob(pattern) if p.is_file())
            if not matches:
                raise BuildError(
                    f"{recipe.name}: package.license_files entry {pattern!r} matches "
                    f"nothing in the source tree"
                )
            found.extend(matches)
    else:
        found = [p for p in sorted(src.iterdir()) if p.is_file() and _LICENSE_NAME.match(p.name)]
        reuse = src / "LICENSES"
        if reuse.is_dir():
            found.extend(sorted(p for p in reuse.iterdir() if p.is_file()))
    # Two globs may match the same file; it is still one text.
    found = list(dict.fromkeys(found))
    names: dict[str, int] = {}
    for p in found:
        names[p.name] = names.get(p.name, 0) + 1
    return [
        (p, p.name if names[p.name] == 1 else p.relative_to(src).as_posix().replace("/", "_"))
        for p in found
    ]


def _report_none(recipe: Recipe) -> None:
    print(
        f"cvcpkg: licence texts: WARNING: {recipe.name} installs none and its source "
        f"has no LICENSE / COPYING / NOTICE at the top level; name them with "
        f"package.license_files"
    )


def collect_licenses(recipe: Recipe, source_dir: Path | None, install_dir: Path) -> list[Path]:
    """Copy the upstream licence texts into ``share/licenses/<name>/``.

    A bundle that is redistributed -- inside an application, or a prefix
    copied to another machine -- has to carry the licence texts of what it
    contains, and most recipes never installed them: in F2Dock's 45-component
    closure only a handful did, each somewhere different (share/doc/mpfr/,
    share/COPYING, share/log4cplus/).  So every build gets them here, in one
    place per package, without the recipe doing anything.

    A recipe that installs ``share/licenses/<name>/`` itself is left alone;
    otherwise the texts :func:`_license_sources` finds are copied.  Returns
    the files written, which is empty when the recipe installed its own or
    nothing was found; the latter is reported, since a bundle without a
    licence text is one nobody can redistribute.
    """
    dest = license_dir(install_dir, recipe.name)
    if dest.exists():
        return []
    if source_dir is None or not source_dir.is_dir():
        print(f"cvcpkg: licence texts: no source tree for {recipe.name}; none collected")
        return []
    sources = _license_sources(recipe, source_dir.resolve())
    if not sources:
        _report_none(recipe)
        return []
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for p, name in sources:
        target = dest / name
        shutil.copyfile(p, target)
        os.chmod(target, 0o644)
        written.append(target)
    print(
        f"cvcpkg: licence texts: share/licenses/{recipe.name}/ "
        f"({', '.join(t.name for t in written)})"
    )
    return written


def _from_prefix_licenses(recipe: Recipe, prefix: Path) -> list[tuple[Path, str]]:
    """The licence texts ``pack --from-prefix`` adds to the staged copy.

    A from-prefix pack never builds, so :func:`collect_licenses` does not run,
    and the prefix belongs to the caller and must not change.  libcvc and
    F2Dock publish this way, from a tree their own CMake installed.  For a
    recipe whose source is ``vendored`` -- the repository it lives in -- the
    texts are found the same way and returned as (source file, path in the
    bundle) pairs for the staged copy and the manifest.  Nothing for a
    prefix that already has ``share/licenses/<name>/`` or a recipe with no
    local source tree.
    """
    if license_dir(prefix, recipe.name).exists() or recipe.source.type != "vendored":
        return []
    try:
        src = _resolve_vendored(recipe.source, recipe.recipe_dir)
    except RecipeError:
        return []
    if not src.is_dir():
        return []
    sources = _license_sources(recipe, src.resolve())
    if not sources:
        _report_none(recipe)
    return [(p, f"share/licenses/{recipe.name}/{name}") for p, name in sources]


# ── Source fetching ─────────────────────────────────────────────


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _source_cache_dir() -> Path | None:
    """Return the source tarball cache directory, or None if caching is disabled.

    Controlled by ``CVCPKG_SOURCE_CACHE_DIR`` (set to empty string to disable).
    Default: ``~/.cache/cvcpkg/sources``.
    """
    env = os.environ.get("CVCPKG_SOURCE_CACHE_DIR")
    if env is not None:
        if not env:
            return None  # explicitly disabled
        return Path(env)
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / "cvcpkg" / "sources"
    return Path.home() / ".cache" / "cvcpkg" / "sources"


def _cache_key(source: SourceSpec) -> str:
    """Return a stable cache key for a tarball source spec."""
    if source.sha256:
        return source.sha256
    # Fallback: hash the URL so we still get some cache benefit
    return hashlib.sha256(source.url.encode()).hexdigest()


# Bounds for fetching a recipe's pinned upstream source.  Looser than the
# install path's (retry.DEFAULT_*): a source download is one big file from a
# third-party host, fetched once per build, and a runner whose resolver or
# uplink blips for a minute should not fail the recipe and every recipe
# behind it.
_SOURCE_FETCH_ATTEMPTS = 5
_SOURCE_FETCH_BUDGET_S = 120.0
_SOURCE_FETCH_MAX_DELAY_S = 30.0


def _urlretrieve_retrying(url: str, path: Path) -> None:
    """``urllib.request.urlretrieve(url, path)``, retrying transport failures.

    Each URL used to get exactly one attempt: on the 2026-10-14 populates about
    55 recipes failed on a DNS outage on one macOS runner ("nodename nor
    servname provided") or connection resets from mirrors on linux/arm64, and
    took their dependents down with them.  What is retried is
    :func:`cvcpkg.retry.is_transient_fetch`: timeouts, resets, 408/429/5xx and
    DNS failures -- never a 404, a certificate failure or a checksum mismatch.
    """
    import urllib.request

    from cvcpkg.retry import is_transient_fetch, with_retry

    with_retry(
        lambda: urllib.request.urlretrieve(url, path),  # noqa: S310
        what=f"download {url}",
        attempts=_SOURCE_FETCH_ATTEMPTS,
        budget_s=_SOURCE_FETCH_BUDGET_S,
        max_delay_s=_SOURCE_FETCH_MAX_DELAY_S,
        transient=is_transient_fetch,
    )


def _fetch_tarball(source: SourceSpec, dest: Path) -> Path:
    """Download an archive (tar.gz/.tar.xz/.tar.bz2/.zip), verify SHA-256, and extract.

    If a source cache directory is configured (default
    ``~/.cache/cvcpkg/sources``), verified archives are stored there
    keyed by SHA-256.  Subsequent builds skip the download entirely
    when the cached file is present and matches.
    """
    import urllib.error
    import urllib.request

    urls = [u for u in (source.url, source.mirror) if u]
    if not urls:
        raise RecipeError("source.type=tarball but no URL specified")

    # Detect archive kind from the primary URL so we know how to extract.
    # We keep the on-disk name suffix aligned with the URL suffix — the
    # sha256 cache key is content-addressed so the cached filename does
    # not need to reflect the format.
    _primary = urls[0].lower()
    _is_zip = _primary.endswith(".zip")
    _suffix = ".zip" if _is_zip else ".tar.gz"
    archive_path = dest / f"source{_suffix}"

    cache_dir = _source_cache_dir()
    cache_hit = False

    # Try the cache first
    if cache_dir is not None:
        key = _cache_key(source)
        cached = cache_dir / f"{key}{_suffix}"
        if cached.is_file():
            # Verify integrity when SHA-256 is known
            if source.sha256:
                actual = _sha256_file(cached)
                if actual == source.sha256:
                    shutil.copy2(str(cached), str(archive_path))
                    cache_hit = True
                # Mismatched cache entry -- re-download
            else:
                # No SHA-256 to check -- trust the cache
                shutil.copy2(str(cached), str(archive_path))
                cache_hit = True

    if not cache_hit:
        last_error: Exception | None = None
        for url in urls:
            try:
                _urlretrieve_retrying(url, archive_path)
                last_error = None
                break
            except (urllib.error.URLError, OSError) as e:
                last_error = e
                if url != urls[-1]:
                    continue
        if last_error is not None:
            raise RecipeError(
                f"failed to download source from {urls}: {last_error}"
            ) from last_error

    if source.sha256:
        actual = _sha256_file(archive_path)
        if actual != source.sha256:
            raise RecipeError(f"SHA-256 mismatch: expected {source.sha256}, got {actual}")

    # Populate cache after successful verification
    if not cache_hit and cache_dir is not None:
        key = _cache_key(source)
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached = cache_dir / f"{key}{_suffix}"
        shutil.copy2(str(archive_path), str(cached))

    # A zip whose URL does not end in .zip (a NuGet .nupkg, a .whl, a download
    # endpoint with no suffix) is still a zip: the URL only picked the cache
    # file's name, the content decides how it is opened.  wtl's .nupkg source
    # went to tarfile and failed with "not a gzip file".
    if not _is_zip and zipfile.is_zipfile(archive_path):
        _is_zip = True

    # Extract
    source_dir = dest / "src"
    source_dir.mkdir()
    if _is_zip:
        with zipfile.ZipFile(archive_path) as zf:
            # Security: reject paths that escape the target directory
            for name in zf.namelist():
                resolved = (source_dir / name).resolve()
                if not str(resolved).startswith(str(source_dir.resolve())):
                    raise RecipeError(f"Zip member escapes target: {name}")
            zf.extractall(source_dir)
    else:
        with tarfile.open(archive_path) as tf:
            # Security: reject paths that escape the target directory
            for member in tf.getmembers():
                resolved = (source_dir / member.name).resolve()
                if not str(resolved).startswith(str(source_dir.resolve())):
                    raise RecipeError(f"Tarball member escapes target: {member.name}")
            if sys.version_info >= (3, 12):
                tf.extractall(source_dir, filter="data")
            else:
                tf.extractall(source_dir)
            materialize_symlinks(tf, source_dir)

    # If strip_components>0, move the inner directory up
    if source.strip_components > 0:
        children = list(source_dir.iterdir())
        if len(children) == 1 and children[0].is_dir():
            inner = children[0]
            stripped = dest / "stripped"
            shutil.move(str(inner), str(stripped))
            shutil.rmtree(source_dir)
            stripped.rename(source_dir)

    return source_dir


def _git_cache_dir() -> Path | None:
    """Bare-mirror cache directory for git sources, or None if disabled.

    Controlled by ``CVCPKG_GIT_CACHE`` (set to empty string to disable).
    Default: ``~/.cache/cvcpkg/git``, alongside the tarball source cache.
    """
    env = os.environ.get("CVCPKG_GIT_CACHE")
    if env is not None:
        if not env:
            return None  # explicitly disabled
        return Path(env)
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / "cvcpkg" / "git"
    return Path.home() / ".cache" / "cvcpkg" / "git"


def _git_offline() -> bool:
    """True when ``CVCPKG_GIT_OFFLINE`` forbids network access.

    The tarball path is fully offline once its cache is warm; this is how the
    git path reaches parity.  It fails loudly rather than quietly reaching out,
    which is the only behaviour an air-gapped build can actually rely on.
    """
    val = os.environ.get("CVCPKG_GIT_OFFLINE", "").strip().lower()
    return val not in ("", "0", "false", "no", "off")


def _mirror_path(cache_dir: Path, url: str) -> Path:
    """Bare-mirror directory for *url* — readable slug plus a hash for uniqueness.

    Splits on both separators and caps the slug: a local Windows path has no
    forward slashes at all, so splitting on "/" alone turned the whole
    ``C:\\Users\\...`` path into the "name" and produced a mirror path long
    enough for git to fail mid-clone with "Filename too long". The hash is what
    guarantees uniqueness; the slug only has to be readable.
    """
    parts = [p for p in re.split(r"[\\/]+", url.rstrip("/\\")) if p]
    tail = parts[-1] if parts else "repo"
    if tail.endswith(".git"):
        tail = tail[:-4]
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", tail).strip("-")[:48] or "repo"
    digest = hashlib.sha256(url.encode()).hexdigest()[:12]
    return cache_dir / f"{slug}-{digest}.git"


def _run_git(args: list[str], cwd: Path | None = None, *, what: str) -> str:
    """Run git, returning stdout; raise RecipeError naming *what* on failure."""
    if shutil.which("git") is None:
        raise RecipeError("source.type=git requires git on PATH, and it was not found")
    proc = subprocess.run(  # noqa: S603
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RecipeError(f"{what} failed: git {' '.join(args)}\n{detail}")
    return proc.stdout.strip()


def _rmtree_force(path: Path) -> None:
    """Remove a tree, clearing the read-only bit git sets on its pack files.

    Windows refuses to unlink a read-only file, so a plain ``rmtree`` on a git
    mirror leaves a half-deleted directory behind — and the next clone then
    fails with "destination path already exists and is not an empty directory",
    which says nothing about the actual cause.
    """

    def _handle(func: Any, p: str, _exc: Any) -> None:
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    if not path.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_handle)
    else:
        shutil.rmtree(path, onerror=_handle)


def _update_mirror(url: str, mirror: Path, *, commit: str) -> None:
    """Ensure *mirror* is a bare clone of *url* containing *commit*.

    Offline, the mirror must already exist and already hold the commit; the
    error names the missing mirror and its URL, because "clone failed" without
    that is unactionable on a machine with no network.
    """
    offline = _git_offline()

    def _has_commit() -> bool:
        if not (mirror / "HEAD").is_file():
            return False
        proc = subprocess.run(  # noqa: S603
            ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
            cwd=str(mirror),
            capture_output=True,
            text=True,
        )
        return proc.returncode == 0

    if _has_commit():
        return

    if offline:
        if not (mirror / "HEAD").is_file():
            raise RecipeError(
                f"CVCPKG_GIT_OFFLINE is set and no mirror exists for {url}\n"
                f"  expected bare mirror at: {mirror}\n"
                f"  warm it with a networked run, or point CVCPKG_GIT_CACHE at "
                f"a populated cache"
            )
        raise RecipeError(
            f"CVCPKG_GIT_OFFLINE is set and the mirror for {url} does not "
            f"contain commit {commit}\n"
            f"  mirror: {mirror}\n"
            f"  the pin moved since the mirror was warmed — re-warm it online"
        )

    if (mirror / "HEAD").is_file():
        # Mirror exists but predates this pin: fetch, don't re-clone.
        _run_git(
            ["fetch", "--prune", "origin", "+refs/*:refs/*"],
            cwd=mirror,
            what=f"updating git mirror for {url}",
        )
    else:
        # A directory with no HEAD is a half-written mirror from an interrupted
        # clone. Clear it rather than letting git refuse a non-empty target.
        _rmtree_force(mirror)
        mirror.parent.mkdir(parents=True, exist_ok=True)
        _run_git(["clone", "--mirror", url, str(mirror)], what=f"cloning git mirror for {url}")

    if not _has_commit():
        raise RecipeError(
            f"commit {commit} is not present in {url} after fetching\n"
            f"  a pinned commit that the remote does not have is either a typo "
            f"or a force-push; cvcpkg will not fall back to a branch tip"
        )


def _submodule_state(work: Path) -> list[tuple[str, str]]:
    """Return sorted ``(path, sha)`` for every initialized submodule, recursively."""
    out = _run_git(
        ["submodule", "status", "--recursive"], cwd=work, what="reading submodule status"
    )
    state: list[tuple[str, str]] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        # " <sha> <path> (<describe>)" — a leading -/+/U marks un-init/modified.
        if line[0] in "-+U":
            line = line[1:]
        parts = line.split()
        if len(parts) >= 2:
            state.append((parts[1], parts[0]))
    return sorted(state)


def _tree_digest(commit: str, submodules: list[tuple[str, str]]) -> str:
    """A deterministic digest of exactly what was checked out.

    The superproject commit plus every submodule's (path, sha), sorted.  Two
    cold-cache runs of the same recipe produce the same digest, and "did the
    source change" is answerable without a network round-trip.

    Sorts its own input rather than trusting the caller to: a digest whose
    value depends on the order git happened to report submodules in would be
    reproducible only by accident.
    """
    h = hashlib.sha256()
    h.update(commit.encode())
    for path, sha in sorted(submodules):
        h.update(b"\0")
        h.update(path.encode())
        h.update(b"\0")
        h.update(sha.encode())
    return h.hexdigest()


def _fetch_git(source: SourceSpec, dest: Path) -> Path:
    """Clone a pinned git commit (optionally with submodules) into ``dest/src``.

    Meets the same contract the tarball path already meets — pinned, verified
    and reproducible offline once the mirror cache is warm:

    * the recipe pins a 40-hex ``commit`` and never a tag, because tags move;
    * the checkout is verified against that commit after the fact;
    * ``submodule_pins`` entries are checked, so a moved submodule is a loud
      failure rather than a silent difference;
    * a bare mirror under ``CVCPKG_GIT_CACHE`` makes re-runs offline-capable,
      and ``CVCPKG_GIT_OFFLINE=1`` refuses to touch the network at all.
    """
    if not source.url:
        raise RecipeError("source.type=git but no URL specified")
    if not source.commit:
        raise RecipeError(
            "source.type=git requires a 40-character `commit` — a tag is a "
            "mutable ref and cannot pin a build"
        )
    if not re.fullmatch(r"[0-9a-f]{40}", source.commit):
        raise RecipeError(
            f"source.commit must be a full 40-character lowercase SHA, got " f"{source.commit!r}"
        )

    work = dest / "src"
    cache_dir = _git_cache_dir()

    if cache_dir is not None:
        mirror = _mirror_path(cache_dir, source.url)
        _update_mirror(source.url, mirror, commit=source.commit)
        origin: str = str(mirror)
    else:
        if _git_offline():
            raise RecipeError(
                "CVCPKG_GIT_OFFLINE is set but the git mirror cache is "
                'disabled (CVCPKG_GIT_CACHE=""), so there is nothing to '
                "build from offline"
            )
        origin = source.url

    _run_git(["clone", "--no-checkout", origin, str(work)], what=f"cloning {source.url}")
    _run_git(
        ["checkout", "--detach", source.commit], cwd=work, what=f"checking out {source.commit}"
    )

    head = _run_git(["rev-parse", "HEAD"], cwd=work, what="verifying HEAD")
    if head != source.commit:
        raise RecipeError(f"checked-out HEAD {head} does not match pinned commit {source.commit}")

    if source.submodules != "none":
        if _git_offline():
            # Submodule URLs in .gitmodules are absolute upstreams, and cvcpkg
            # does not mirror them per-module yet, so there is nothing on disk
            # to fetch them from. Say so instead of failing later inside git.
            raise RecipeError(
                "CVCPKG_GIT_OFFLINE with source.submodules is not supported "
                "yet: submodules are fetched from their own upstream URLs and "
                "cvcpkg mirrors only the superproject. Warm the checkout "
                "online first, or vendor the tree."
            )
        # 'shallow' takes the top level only; 'recursive' follows the nesting.
        args = ["submodule", "update", "--init"]
        if source.submodules == "recursive":
            args.append("--recursive")
        # depth=0 means "full history", for a submodule whose build reads it.
        if source.depth:
            args += ["--depth", str(source.depth), "--recommend-shallow"]
        _run_git(args, cwd=work, what="initializing submodules")

    state = _submodule_state(work) if source.submodules != "none" else []

    # Verify declared pins. The gitlink already decides what gets checked out,
    # so a mismatch here means the RECIPE is stale relative to the superproject
    # bump — which is exactly the review signal the pins exist to produce.
    if source.submodule_pins:
        actual = dict(state)
        problems = []
        for path, want in sorted(source.submodule_pins.items()):
            got = actual.get(path)
            if got is None:
                problems.append(f"  {path}: declared in submodule_pins but not checked out")
            elif got != want:
                problems.append(f"  {path}: pinned {want}, superproject has {got}")
        if problems:
            raise RecipeError(
                "submodule pins do not match the superproject:\n"
                + "\n".join(problems)
                + "\nupdate source.submodule_pins to match, or move the commit pin back"
            )

    digest = _tree_digest(source.commit, state)
    (dest / "git-tree-digest.txt").write_text(digest + "\n", encoding="utf-8")

    # .git is deliberately KEPT. Plenty of CMake projects — Mitsuba among them —
    # derive a version string from `git describe` at configure time, and
    # deleting the metadata would break them in a way that looks like a build
    # bug rather than a fetch decision. The tree is pinned either way, so
    # keeping it costs reproducibility nothing.
    return work


def _resolve_vendored(source: SourceSpec, recipe_dir: Path) -> Path:
    """Locate vendored source tree relative to the repo."""
    if not source.path:
        raise RecipeError("source.type=vendored but no path specified")
    # First check _vendored/ sibling (used by remote builder recipe bundles)
    bundled = (recipe_dir.parent / "_vendored" / source.path).resolve()
    if bundled.is_dir():
        return bundled
    # Fall back to repo root (parent of recipes/) for local builds
    repo_root = recipe_dir.parent.parent
    src = (repo_root / source.path).resolve()
    if not src.is_dir():
        raise RecipeError(f"Vendored source not found: {src}")
    return src


def _resolve_artifact_entry(source: SourceSpec, key: str, entry: Any) -> tuple[str, str, str]:
    """Turn one ``artifacts`` map entry (bare filename or mapping) into
    ``(url, sha256, filename)``."""
    if isinstance(entry, str):
        filename = entry
        url = f"{source.base_url.rstrip('/')}/{filename}" if source.base_url else filename
        return url, source.sha256, filename

    filename = entry.get("file", "")
    url = entry.get("url", "")
    if not url:
        if not filename:
            raise RecipeError(f"artifact {key} has neither 'url' nor 'file'")
        if not source.base_url:
            raise RecipeError(f"artifact {key} uses 'file' but recipe has no base_url")
        url = f"{source.base_url.rstrip('/')}/{filename}"
    if not filename:
        filename = url.rsplit("/", 1)[-1]
    return url, entry.get("sha256", ""), filename


def _platform_wheel_keys(source: SourceSpec, platform: str, arch: str) -> list[str]:
    """Artifact keys carrying a wheel for *platform*/*arch*, in stable order.

    A column recipe pins exactly one wheel per platform, so this is the bare
    ``{platform}-{arch}`` key (or empty when only ``any``/top-level applies).
    ``{platform}-{arch}-cpNN`` sibling keys were the retired per-version
    fan-out shape — they are still collected here so the fetch layer can
    reject them loudly instead of silently installing an arbitrary one
    (recipes/_common only installs a single wheel now).
    """
    prefix = f"{platform}-{arch}"
    return sorted(k for k in source.artifacts if k == prefix or k.startswith(f"{prefix}-"))


#: Architecture spellings that mean the same machine.  Recipes are keyed on
#: cvcpkg's canonical names, but upstream download URLs (and therefore the
#: humans transcribing them) frequently use the other spelling — `wasmer`
#: ships a `linux-aarch64` artifact that would otherwise look like "no arm64
#: support at all".
_ARCH_ALIASES: dict[str, tuple[str, ...]] = {
    "arm64": ("arm64", "aarch64"),
    "aarch64": ("aarch64", "arm64"),
    "x86_64": ("x86_64", "amd64"),
    "amd64": ("amd64", "x86_64"),
}


def _artifacts_cover(recipe: Recipe, platform: str, arch: str) -> bool:
    """Does *recipe* have a prebuilt artifact for *platform*/*arch*?

    Only meaningful for recipes that ship PREBUILT artifacts — a recipe built
    from source has no ``artifacts`` map and is always eligible, as is one
    keyed ``any`` (a pure-Python wheel).

    This exists because ``source.artifacts`` already IS the platform/arch
    constraint, and it is the only place that information lives: the recipe
    schema has no ``arch`` field, and duplicating the fact into one would just
    give it somewhere to drift from.  Without this filter a linux/arm64 run
    attempts every x86_64-only wheel — torch, triton, wand, the 14
    nvidia-*-cu12 CUDA redistributables — and each dies deep in the build with
    ``no artifact for linux-arm64``, which reads like breakage rather than
    "not applicable here".  27 recipes did exactly that on the first arm64
    populate.

    Deliberately NOT applied inside a direct ``cvcpkg build <name>``: asking
    for one recipe by name should still fail loudly, so a mistyped artifact
    key is an error rather than a silent no-op.
    """
    arts = getattr(recipe.source, "artifacts", None)
    if not arts:
        return True
    if "any" in arts:
        return True
    if not arch:
        return True
    for candidate in _ARCH_ALIASES.get(arch, (arch,)):
        prefix = f"{platform}-{candidate}"
        if any(k == prefix or k.startswith(f"{prefix}-") for k in arts):
            return True
    return False


def _not_applicable(recipes: Sequence[Recipe], platform: str, arch: str) -> dict[str, str]:
    """Recipes that cannot be built for *platform*/*arch*, with the reason.

    A recipe with no artifact for it (:func:`_artifacts_cover`), and every
    recipe that depends on one, build or runtime, directly or not.  Building a
    dependent anyway only moved the failure into it: on linux/arm64,
    pillow-cp311 (x86_64/Windows/macOS-arm64 wheels only) was skipped, and
    weasyprint-cp311, which needs it, built and then failed its own import
    check ("No module named 'PIL'").

    Likewise a recipe whose matrix entries for *platform* all list host
    arches (``arch: [x86_64]``) none of which is *arch* (:func:`_arch_hosts`):
    haiku-image builds an x86_64 cross-toolchain and image, and failed on the
    linux/arm64 runners.
    """
    tag = f"{platform}-{arch}"
    phrase: dict[str, str] = {}
    reasons: dict[str, str] = {}
    for r in recipes:
        if not _artifacts_cover(r, platform, arch):
            phrase[r.name] = f"has no {tag} artifact"
            reasons[r.name] = f"no {tag} artifact"
            continue
        hosts = _arch_hosts(r, platform, arch)
        if hosts:
            phrase[r.name] = f"is built on {hosts} hosts only"
            reasons[r.name] = f"no {tag} build ({hosts} hosts only)"
    root = {name: name for name in reasons}
    changed = True
    while changed:
        changed = False
        for r in recipes:
            if r.name in root:
                continue
            for dep in _dep_names(r, platform):
                dep = dep.rsplit("/", 1)[-1]
                if dep in root:
                    root[r.name] = root[dep]
                    via = "" if dep == root[dep] else f" (through {dep})"
                    reasons[r.name] = f"depends on {root[dep]}, which {phrase[root[dep]]}{via}"
                    changed = True
                    break
    return reasons


def _arch_hosts(recipe: Recipe, platform: str, arch: str) -> str:
    """The host arches *recipe* is limited to on *platform*, when *arch* is not one.

    "" when it can be built here: no host *arch* given, no matrix entry for the
    platform, or an entry without an ``arch`` list (any host).
    """
    entries = [
        m for m in recipe.build_matrix if m.platform in (platform, platform_family(platform), "any")
    ]
    if not arch or not entries or any(not m.arch for m in entries):
        return ""
    allowed = {a for m in entries for a in (m.arch or [])}
    if any(a in allowed for a in _ARCH_ALIASES.get(arch, (arch,))):
        return ""
    return "/".join(sorted(allowed))


def _resolve_artifact(source: SourceSpec, platform: str, arch: str) -> tuple[str, str, str]:
    """Resolve the ``artifacts`` entry for *platform*/*arch*.

    Returns ``(url, sha256, filename)``.  Entries may be a bare filename
    (joined onto ``base_url``) or a mapping carrying its own ``url``/``file``
    and ``sha256``.  A recipe with no ``artifacts`` map falls back to the
    top-level ``url``/``sha256`` — that is the ``platform: any`` case (a pure
    Python wheel is valid everywhere).
    """
    if not source.artifacts:
        if not source.url:
            raise RecipeError("no artifacts map and no source.url to fall back on")
        return source.url, source.sha256, source.url.rsplit("/", 1)[-1]

    key = f"{platform}-{arch}"
    entry = source.artifacts.get(key)
    if entry is None:
        # Accept the other common spelling of the same machine before giving
        # up (linux-aarch64 vs linux-arm64); see _ARCH_ALIASES.
        for _alias in _ARCH_ALIASES.get(arch, ()):
            entry = source.artifacts.get(f"{platform}-{_alias}")
            if entry is not None:
                key = f"{platform}-{_alias}"
                break
    if entry is None:
        # Platform-independent ('any') fallback: a recipe whose only artifact is
        # keyed ``any`` (a pure-Python ``py3-none-any`` wheel — valid on every
        # host) resolves for any concrete platform/arch, and for the synthetic
        # ``any``/``noarch`` build identity a noarch recipe is packaged under.
        entry = source.artifacts.get("any")
    if entry is None:
        available = ", ".join(sorted(source.artifacts)) or "(none)"
        raise RecipeError(f"no artifact for {key}; recipe provides: {available}")

    return _resolve_artifact_entry(source, key, entry)


def _download_pinned_wheel(url: str, sha256: str, filename: str, source_dir: Path) -> Path:
    """Download one pinned wheel into *source_dir*, sha256-verified, via cache.

    Phase 7 requires every wheel to be sha256-pinned, so a missing hash is an
    error, not a warning.
    """
    import urllib.error
    import urllib.request

    if not sha256:
        raise RecipeError(f"python_wheel artifact {filename} has no sha256 (pinning is required)")

    wheel_path = source_dir / filename
    cache_dir = _source_cache_dir()
    cached = cache_dir / f"{sha256}.whl" if cache_dir is not None else None
    if cached is not None and cached.is_file() and _sha256_file(cached) == sha256:
        shutil.copy2(str(cached), str(wheel_path))
        return wheel_path

    try:
        _urlretrieve_retrying(url, wheel_path)
    except (urllib.error.URLError, OSError) as e:
        raise RecipeError(f"failed to download wheel from {url}: {e}") from e

    actual = _sha256_file(wheel_path)
    if actual != sha256:
        raise RecipeError(f"SHA-256 mismatch for {filename}: expected {sha256}, got {actual}")

    if cached is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)  # type: ignore[union-attr]
        shutil.copy2(str(wheel_path), str(cached))
    return wheel_path


def _fetch_python_wheel(source: SourceSpec, dest: Path, platform: str, arch: str) -> Path:
    """Download and sha256-verify THE pinned wheel for platform/arch; do not
    unpack it.

    pip parses the compatibility tags out of the wheel *filename*, so the
    artifact keeps its upstream name.  Every python package is a
    per-interpreter column recipe pinning exactly one wheel per platform;
    ``{plat}-{arch}-cpNN`` sibling keys (the retired per-version fan-out
    shape) are a hard error — the single-wheel install helper would
    otherwise silently pick an arbitrary one.
    """
    source_dir = dest / "src"
    source_dir.mkdir(exist_ok=True)

    keys = _platform_wheel_keys(source, platform, arch)
    if len(keys) > 1:
        raise RecipeError(
            f"python_wheel artifacts carry per-interpreter sibling keys "
            f"{keys!r}: the per-version fan-out recipe shape is retired — "
            f"split the package into one -cpNN column recipe per interpreter"
        )
    if keys:
        url, sha256, filename = _resolve_artifact_entry(source, keys[0], source.artifacts[keys[0]])
        _download_pinned_wheel(url, sha256, filename, source_dir)
    else:
        # No platform-specific key: the ``any`` (noarch) or top-level single-wheel
        # fallback that _resolve_artifact already encodes.
        url, sha256, filename = _resolve_artifact(source, platform, arch)
        _download_pinned_wheel(url, sha256, filename, source_dir)
    return source_dir


#: Builder capability for recipes whose source is a source package
#: (source.type=package).  Advertised by every builder running this code;
#: required by the jobs of such recipes (see cli/_builds.py).
SOURCE_PACKAGES_CAPABILITY = "source_packages"


def _settle_mtimes(root: Path) -> None:
    """Give every file, directory and symlink under *root* one modification time.

    A source package's tree reaches a build without upstream's timestamps:
    staging copied it file by file (``cp -R`` in ``_common/stage-source.sh``
    before it kept them), so files ended up newer or older than one another in
    copy order.  An autotools tree then looks out of date -- ``configure.ac``
    newer than ``aclocal.m4`` -- and ``make`` tries to regenerate it, which
    needs the exact automake that made the release:
    ``aclocal-1.16: command not found`` building pthread-stubs from
    pthread-stubs-src.  With one time throughout, no prerequisite is newer
    than its target, so the generated files are used as shipped, as they are
    when the release tarball is unpacked; a recipe patch applied after this
    still makes its files newer, as it should.
    """
    now = time.time()
    follow = os.utime in os.supports_follow_symlinks
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                if follow:
                    os.utime(path, (now, now), follow_symlinks=False)
                continue
            os.utime(path, (now, now))
    os.utime(root, (now, now))


def _fetch_source_package(source: SourceSpec, dest: Path, prefixes: Sequence[Path | None]) -> Path:
    """Copy the staged tree of the source recipe *source.package* to ``dest/src``.

    A source recipe (docs/source-recipes.md) stages the pristine upstream tree
    at ``src/<name>/`` of its bundle, and a recipe that builds it declares it
    in ``depends.build``, so it is installed into the build prefix (or the one
    shared prefix of a pack-all run) before this recipe builds.  The tree is
    copied, not used in place: patches and in-tree builds must not modify the
    shared staged copy another recipe may build from too.
    """
    name = source.package
    if not name:
        raise RecipeError("source.type=package but no source.package named")
    searched = []
    for prefix in prefixes:
        if prefix is None:
            continue
        staged = Path(prefix) / "src" / name
        searched.append(str(staged))
        if staged.is_dir():
            source_dir = dest / "src"
            if source_dir.exists():
                shutil.rmtree(source_dir)
            shutil.copytree(staged, source_dir, symlinks=True)
            _settle_mtimes(source_dir)
            return source_dir
    raise RecipeError(
        f"source package {name} is not staged (looked in {', '.join(searched) or 'no prefix'}); "
        f"declare it in depends.build so it is installed before this recipe builds"
    )


def fetch_source(
    recipe: Recipe,
    work_dir: Path,
    *,
    platform: str = "",
    arch: str = "",
    source_prefixes: Sequence[Path | None] = (),
) -> Path:
    """Fetch or locate the source tree for a recipe.

    *platform*/*arch* select the entry from an ``artifacts`` map; they
    default to the host, which is what a native build wants.
    *source_prefixes* are where a ``type: package`` source's staged tree is
    looked for (the build prefix first, then the deps prefix).
    """
    src = recipe.source
    if src.type == "package":
        return _fetch_source_package(src, work_dir, source_prefixes)
    if src.type == "tarball":
        if src.artifacts:
            # A prebuilt toolchain differs per host (llvm-mingw ships x86_64 and
            # aarch64 tarballs): pick this platform's entry, as for an sdist.
            # _artifacts_cover skips a platform/arch with none in pack-all.
            url, sha256, _ = _resolve_artifact(
                src, platform or detect_platform(), arch or detect_arch()
            )
            if not sha256:
                raise RecipeError("tarball artifacts require a sha256 (pinning is required)")
            return _fetch_tarball(replace(src, url=url, sha256=sha256, mirror=""), work_dir)
        return _fetch_tarball(src, work_dir)
    if src.type == "vendored":
        return _resolve_vendored(src, recipe.recipe_dir)
    if src.type == "python_wheel":
        return _fetch_python_wheel(
            src, work_dir, platform or detect_platform(), arch or detect_arch()
        )
    if src.type == "python_sdist":
        # An sdist is just a tarball whose URL may be platform-resolved.
        url, sha256, _ = _resolve_artifact(
            src, platform or detect_platform(), arch or detect_arch()
        )
        if not sha256:
            raise RecipeError("python_sdist requires a sha256 (pinning is required)")
        return _fetch_tarball(replace(src, url=url, sha256=sha256, mirror=""), work_dir)
    if src.type in ("vcpkg", "brew", "apt", "prebuilt", "none"):
        # These are handled by the build script itself (or, for ``none``,
        # there is nothing to fetch: data-only recipes stage their payload
        # out-of-band and are packed with --from-prefix); return a dummy
        # source directory.
        dummy = work_dir / "src"
        dummy.mkdir(exist_ok=True)
        return dummy
    if src.type == "git":
        return _fetch_git(src, work_dir)
    raise RecipeError(f"Unknown source type: {src.type}")


# ── Patch application ──────────────────────────────────────────


def apply_patches(recipe: Recipe, source_dir: Path) -> None:
    """Apply patches listed in the recipe.

    Tries ``git apply`` first (widely available, tolerant of modern
    unified diffs) and falls back to ``patch -p1`` when git isn't on
    PATH or rejects the diff.  This ordering matters on Windows,
    where Strawberry Perl ships an ancient ``patch.exe`` (2.5.9,
    year 2003) that asserts out on any diff with git-mailbox headers
    or new-style hunk markers.
    """
    for patch_file in recipe.patches:
        patch_path = (recipe.recipe_dir / patch_file).resolve()
        # Security: ensure patch file doesn't escape the recipe directory
        if not str(patch_path).startswith(str(recipe.recipe_dir.resolve())):
            raise RecipeError(f"Patch path escapes recipe directory: {patch_file}")
        if not patch_path.is_file():
            raise RecipeError(f"Patch file not found: {patch_path}")

        attempts: list[list[str]] = []
        if shutil.which("git") is not None:
            attempts.append(["git", "apply", "-p1", "--whitespace=nowarn", str(patch_path)])
        attempts.append(["patch", "-p1", "-i", str(patch_path)])

        last_err = ""
        applied = False
        for cmd in attempts:
            result = subprocess.run(
                cmd,
                cwd=source_dir,
                check=False,
                capture_output=True,
            )
            if result.returncode == 0:
                applied = True
                break
            last_err = result.stderr.decode(errors="replace").strip() or last_err
        if not applied:
            raise RecipeError(f"Failed to apply patch {patch_file}: {last_err}")


# ── Build execution ────────────────────────────────────────────


def _select_matrix_entry(recipe: Recipe, platform: str, host_platform: str = "") -> MatrixEntry:
    """Pick the matrix entry matching the target platform.

    When *host_platform* is given (e.g. ``"linux"``, ``"windows"``),
    prefer entries whose ``host_platform`` matches.  This allows
    cross-compilation recipes (like wasm) to select the correct build
    script for the current host OS.

    Falls back to the first ``platform`` match when no
    ``host_platform`` match is found.

    A platform with a family (``freebsd15`` -> ``freebsd``) uses its family's
    entries when it has none of its own.  Platform-independent recipes
    (``platform: any``) are matched when no exact or family entry exists.
    """
    # Normalize short platform names to recipe matrix names.
    _plat_aliases = {"win": "windows"}
    norm_platform = _plat_aliases.get(platform, platform)
    norm_host = _plat_aliases.get(host_platform, host_platform) if host_platform else ""
    family = platform_family(norm_platform)

    def _pick(names: tuple[str, ...]) -> MatrixEntry | None:
        first: MatrixEntry | None = None
        for entry in recipe.build_matrix:
            if entry.platform in names:
                if norm_host and entry.host_platform in (host_platform, norm_host):
                    return entry
                if first is None:
                    first = entry
        return first

    chosen = _pick((platform, norm_platform))
    if chosen is None and family != norm_platform:
        chosen = _pick((family,))
    if chosen is not None:
        return chosen
    any_fallback = next((e for e in recipe.build_matrix if e.platform == "any"), None)
    if any_fallback is not None:
        return any_fallback
    raise RecipeError(
        f"No build matrix entry for platform '{platform}' in recipe '{recipe.name}'. "
        f"Available: {[e.platform for e in recipe.build_matrix]}"
    )


@dataclass
class BuildContext:
    """All paths and settings for a single build invocation."""

    recipe: Recipe
    platform: str
    config: str  # release | debug
    link: str  # shared | static
    prefix: Path
    source_dir: Path
    build_dir: Path
    install_dir: Path
    work_dir: Path
    keep_build_dir: bool = False
    host_platform: str = ""
    cross_toolchain_env: dict[str, str] = field(default_factory=dict)
    # Separate prefix for everything the build needs but the deliverable must
    # not ship: build-dependency closure (host tools, cross-toolchains, staged
    # source packages under ``src/<name>``).  Placement is decided by the
    # dependency *edge* -- ``depends.build`` lands here, ``depends.runtime``
    # lands in ``prefix``.  None => no separation (same as prefix).
    build_prefix: Path | None = None
    # A cross build's host tools: the recipe's ``depends.host_tools`` resolved
    # for the BUILD machine (a native python3.12 for VTK's wasm wrapping, which
    # the wasm python312 bundle in ``prefix`` cannot stand in for).  Kept apart
    # from ``prefix``/``build_prefix``, which hold the target's closure: the
    # native and target bundles of one recipe overlap (include/python3.12).
    # Exported as CVC_HOST_PREFIX, its bin/ first on PATH.  None => none.
    host_prefix: Path | None = None
    # The build's TMPDIR on POSIX hosts (see _build_env).  None => <work_dir>/tmp.
    # The fleet builder passes a short per-job directory instead, because its
    # nested work dirs are too long for a unix socket under them.
    tmp_dir: Path | None = None


# Platforms whose ldconfig(8) maintains a SYSTEM-WIDE hints cache that it
# rebuilds from scratch by default -- ``ldconfig dir...`` REPLACES the search
# path, and only ``ldconfig -m dir...`` merges into it.  A build step that runs
# ldconfig as root on these therefore rewrites machine-global state.
#
# OpenBSD is the platform this was found on.  Its /etc/rc seeds the hints with
# /usr/local/lib and /usr/X11R6/lib at boot; a bare ``ldconfig`` (the reflex
# that is correct on Linux, and common in install hooks) rebuilds them from the
# built-in /usr/lib alone, so both directories silently vanish and every package
# under /usr/local stops resolving -- including python's own libpython:
#
#   ld.so: python3.12: can't load library 'libpython3.12.so.0.0'
#
# FreeBSD has the same replace-by-default semantics for /var/run/ld-elf.so.hints
# and is covered pre-emptively.  NetBSD is deliberately absent: it ships no
# hints cache at all (no /var/run/ld.so.hints, no /etc/ld.so.conf), so there is
# nothing for a build to corrupt.
_LDCONFIG_HINTS_PLATFORMS = frozenset({"openbsd", "freebsd"})


def _macos_fallback_lib_path(env: dict[str, str], lib_dirs: list[str]) -> None:
    """Put *lib_dirs* on macOS's dyld search path without shadowing the system.

    ``DYLD_LIBRARY_PATH`` is searched by leaf name BEFORE a library's own
    install path, for every process in the build -- Apple's toolchain
    included.  The llvm, llvm18 and llvm20 bundles ship ``lib/libLTO.dylib``,
    so with one of them in the prefix Xcode's ranlib and ld loaded LLVM's
    libLTO instead of Xcode's.  That libLTO cannot read Apple clang's bitcode,
    so every -flto archive got an empty table of contents and the link failed
    (wasmedge on macOS arm64: undefined fmt symbols from libfmt.a).
    ``DYLD_FALLBACK_LIBRARY_PATH`` is only searched when a library is not found
    at its install path (or through the binary's rpaths), which is all a prefix
    tool needs.  Setting it replaces dyld's default fallback, so that default
    stays at the end.  A caller's own ``DYLD_LIBRARY_PATH`` is left alone.
    """
    existing = env.get("DYLD_FALLBACK_LIBRARY_PATH", "") or "/usr/local/lib:/usr/lib"
    env["DYLD_FALLBACK_LIBRARY_PATH"] = ":".join([*lib_dirs, existing])


def _install_ldconfig_shim(ctx: BuildContext) -> Path | None:
    """Stage a no-op ``ldconfig`` for the build to find ahead of the real one.

    cvcpkg never needs a build to touch the system hints cache: everything it
    installs is found through the prefix search paths this same function's
    caller exports (``LD_LIBRARY_PATH`` and friends) and, at run time, through
    RPATH.  Any ldconfig a build *does* run is therefore pure side effect on
    the shared builder VM -- at best littering the hints with the job's own
    scratch directories, at worst dropping the system ones.

    Both happened on the OpenBSD builder: libtool's ``finish_cmds`` is
    ``ldconfig -m $libdir``, which only ever appends, so it left seven dead
    ``.../cvcpkg-job-*/install/lib`` entries behind; something else ran a
    non-merging ldconfig that dropped /usr/local/lib outright.

    Shimming covers both without having to identify every caller, because
    libtool resolves ldconfig through ``PATH`` (its finish_cmds *appends*
    ``/sbin``, so a shim at the front wins).  Returns the shim directory, or
    None on platforms with no hints cache to protect.

    Read-only queries are forwarded to the real binary so anything genuinely
    inspecting the cache still works; every mutating form exits 0 silently.
    A build that calls ``/sbin/ldconfig`` by absolute path still bypasses this
    -- the release workflow re-merges the system directories before each build
    as a backstop for that case.
    """
    if platform_family(ctx.platform) not in _LDCONFIG_HINTS_PLATFORMS:
        return None
    # Cache-restore builds synthesise a context whose build_dir IS the prefix
    # (see the cache.restore branch of build_recipe).  No build script runs
    # there, so there is nothing to shim -- and writing into it would leave the
    # shim sitting in a deliverable.
    if ctx.build_dir in (ctx.prefix, ctx.install_dir):
        return None
    shim_dir = ctx.build_dir / ".cvcpkg-shims"
    try:
        shim_dir.mkdir(parents=True, exist_ok=True)
        shim = shim_dir / "ldconfig"
        shim.write_text(
            "#!/bin/sh\n"
            "# cvcpkg build shim -- see builder._install_ldconfig_shim.\n"
            "# Builds must not rewrite this machine's shared-library cache.\n"
            'case "${1:-}" in\n'
            '    -r) exec /sbin/ldconfig "$@" ;;\n'
            "esac\n"
            "exit 0\n"
        )
        shim.chmod(0o755)
    except OSError:
        # Never fail a build over the shim; the worst case is the old behaviour.
        return None
    return shim_dir


def _script_base_env() -> dict[str, str]:
    """``os.environ`` minus cvcpkg's credentials: the base of a build or test
    script's environment.

    Recipe scripts are third-party code, and their environment ends up in
    build logs.  ``cvcpkg builder run`` already drops its tokens from its own
    environment at startup; this covers every other way into a build (a local
    ``cvcpkg build`` with ``CVCPKG_TOKEN`` exported, an embedding caller).  See
    cvcpkg.tokenenv.
    """
    from cvcpkg.tokenenv import scrub_token_env

    env = os.environ.copy()
    scrub_token_env(env)
    return env


def sets_build_tmpdir() -> bool:
    """Whether :func:`_build_env` gives the build a TMPDIR of its own.

    POSIX hosts only: Windows tools read TMP/TEMP, and some MSVC builds are
    sensitive to the longer path.
    """
    return sys.platform != "win32"


#: What Python's multiprocessing forkserver adds to TMPDIR for its listening
#: socket, ``/pymp-XXXXXXXX/listener-XXXXXXXX``.  compileall -j0 and a Pool
#: start one wherever the start method is forkserver, the default from 3.14.
_FORKSERVER_SOCKET_TAIL = 32


def _sun_path_size(platform: str = "") -> int:
    """``sizeof(sockaddr_un.sun_path)``, NUL included: 108 on Linux, 104 on the
    BSDs and macOS (and assumed anywhere else)."""
    return 108 if (platform or sys.platform).startswith("linux") else 104


def _tmpdir_socket_warning(tmpdir: str, platform: str = "") -> str:
    """A warning when Python's forkserver socket would not fit under *tmpdir*.

    An AF_UNIX path that does not fit sun_path fails to bind, and the tool that
    tried may not say so: CPython's ``make install`` runs ``compileall -j0``
    from a ``-`` recipe line, so the fleet's python312/313/313t bundles built
    since cvcpkg 2.5.2 shipped without stdlib .pyc, and the log said only
    "Error 1 (ignored)".  Returns ``""`` when the socket fits.
    """
    size = len(os.fsencode(tmpdir))
    limit = _sun_path_size(platform)
    if size + _FORKSERVER_SOCKET_TAIL < limit:
        return ""
    return (
        f"cvcpkg: warning: TMPDIR is {size} bytes, too long for a unix socket under it "
        f"(sun_path is {limit} bytes; Python's forkserver binds TMPDIR + "
        f"{_FORKSERVER_SOCKET_TAIL}): {tmpdir}"
    )


def _build_env(ctx: BuildContext, matrix: MatrixEntry) -> dict[str, str]:
    """Construct the environment for the build script."""
    env = _script_base_env()
    # Standard CVC env vars (§7.3 of the roadmap)
    # Resolve symlinks so build systems that reject symlinked paths
    # (e.g. Qt6) work on macOS where /var -> /private/var.
    env["CVC_PREFIX"] = str(ctx.install_dir.resolve())
    env["CVC_SOURCE_DIR"] = str(ctx.source_dir.resolve())
    env["CVC_BUILD_DIR"] = str(ctx.build_dir.resolve())
    env["CVC_INSTALL_DIR"] = str(ctx.install_dir.resolve())
    # The family, so a recipe's `case "$CVC_PLATFORM" in freebsd)` covers the
    # freebsd15 column too; CVC_CATALOG_PLATFORM is the catalog key itself.
    env["CVC_PLATFORM"] = platform_family(ctx.platform)
    env["CVC_CATALOG_PLATFORM"] = ctx.platform
    env["CVC_CONFIG"] = ctx.config
    env["CVC_LINK"] = ctx.link
    env["CVC_COMPONENT"] = ctx.recipe.name
    env["CVC_VERSION"] = ctx.recipe.upstream_version
    # The minted identity, for build scripts that must WRITE their own version
    # into a generated file (an image descriptor, a version header).  These
    # reflect the recipe as committed; `pack --bump` / `--cvc-revision` re-stamp
    # the revision AFTER the build script has run, so a bumped pack leaves such
    # a generated file at the committed revision.
    env["CVC_REVISION"] = str(ctx.recipe.cvc_revision)
    env["CVC_FULL_VERSION"] = ctx.recipe.full_version
    env["CVC_RECIPE_DIR"] = str(ctx.recipe.recipe_dir)

    # Scratch for the build's tools (compilers, pip, configure scripts) inside
    # this build's own work dir, so it is deleted with the build and is on the
    # volume a builder measures and sweeps.  In the system /tmp, what a killed or
    # crashed build left behind accumulated until /tmp filled, and then every
    # job on that builder failed in its first second (openbsd-build-2, populate
    # 2026-10-19: "[Errno 28] No space left on device" on 9 jobs).  A caller
    # whose work dir is deep passes a shorter ctx.tmp_dir on the same volume:
    # the fleet's <work_dir>/tmp is 79 bytes for python312, and a unix socket
    # under it does not fit (see _tmpdir_socket_warning).
    if sets_build_tmpdir():
        tmp = ctx.tmp_dir or ctx.work_dir / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        env["TMPDIR"] = str(tmp.resolve())

    # CVC_DEPS_PREFIX tells build.sh where to find previously-built
    # dependencies.  When building into a shared prefix this equals
    # install_dir; callers building into isolated per-component dirs
    # can override via the prefix field.
    env["CVC_DEPS_PREFIX"] = str(ctx.prefix)

    # Phase 7: wheel/sdist recipes tell _common/python-wheel.{sh,ps1} which
    # interpreter in the prefix to install into and test under.
    if ctx.recipe.python is not None:
        env["CVC_PYTHON_ABI"] = ctx.recipe.python.abi
        env["CVC_PYTHON_INTERPRETER"] = ctx.recipe.python.interpreter
        if ctx.recipe.python.manylinux_min:
            env["CVC_PYTHON_MANYLINUX_MIN"] = ctx.recipe.python.manylinux_min
        if ctx.recipe.python.free_threaded:
            # Belt and braces: a free-threaded child process must not silently
            # re-enable the GIL just because some extension asked for it.
            env["PYTHON_GIL"] = "0"
        # Every python package is a per-interpreter column recipe
        # (<name>-cpNNN[t]) installing only into its own interpreter's
        # site-packages — there is no cross-interpreter fan-out.

    build_type = "Release" if ctx.config == "release" else "Debug"
    env["CMAKE_BUILD_TYPE"] = build_type
    # The _common/env-*.sh scripts (and env-windows.ps1 via winhost) key off
    # CVC_BUILD_TYPE and re-derive CMAKE_BUILD_TYPE from it, defaulting to
    # Release when unset — without this export every recipe sourcing them
    # silently built Release regardless of --config.
    env["CVC_BUILD_TYPE"] = build_type
    env.setdefault("BUILD_SHARED_LIBS", "ON" if ctx.link == "shared" else "OFF")

    # Cross-compilation: set CVC_HOST_PLATFORM when the matrix
    # entry specifies a host_platform different from the target.
    if matrix.host_platform:
        env["CVC_HOST_PLATFORM"] = matrix.host_platform

    # Apply cross-toolchain environment variables.  Toolchain recipes
    # (e.g. emsdk) declare ``cross_toolchain.env`` entries that should
    # be set when building recipes for their target platforms.  The
    # builder installs toolchains into the prefix before target recipes
    # are built, so we point these env vars at the prefix.
    # Always override — the builder may have stale values (e.g. from
    # a systemd Environment= line) that must not shadow the resolved
    # per-build prefix path.
    # The build-dependency closure (host tools, cross-toolchains, staged source
    # packages) may live in a separate build prefix so the deliverable --prefix
    # ships only the runtime closure; fall back to the install prefix when the
    # separation is disabled.
    build_prefix = ctx.build_prefix or ctx.prefix
    if ctx.cross_toolchain_env:
        for var, tpl in ctx.cross_toolchain_env.items():
            env[var] = tpl.replace("${PREFIX}", str(build_prefix))

    # Build scripts get two search roots: CVC_DEPS_PREFIX (above) is the
    # install prefix holding the runtime closure (headers/libs to link);
    # CVC_BUILD_PREFIX holds the build closure -- host tools on PATH and
    # staged source packages at ``src/<name>`` (see _common/stage-source.sh).
    env["CVC_BUILD_PREFIX"] = str(build_prefix.resolve())
    # A cross build's host tools (BuildContext.host_prefix).  Always set or
    # removed, never inherited: a stale value from the builder's own
    # environment must not point a native build at another job's tree.
    if ctx.host_prefix is not None:
        env["CVC_HOST_PREFIX"] = str(ctx.host_prefix.resolve())
    else:
        env.pop("CVC_HOST_PREFIX", None)

    # Ensure host tools (cmake, ninja, protoc, toolchains, ...) are found
    # before system versions.  A cross build's host prefix comes first (its
    # tools run on this machine; the build prefix may hold target binaries),
    # then the build prefix.
    bin_dirs: list[str] = []
    _host_bin = () if ctx.host_prefix is None else (ctx.host_prefix / "bin",)
    for _d in (*_host_bin, (build_prefix / "bin"), (ctx.prefix / "bin"), (ctx.install_dir / "bin")):
        _s = str(_d.resolve())
        if _s not in bin_dirs:
            bin_dirs.append(_s)
    # Ahead of everything, including the prefix: this has to win over the real
    # /sbin/ldconfig that libtool appends to PATH for its finish_cmds.
    _shim_dir = _install_ldconfig_shim(ctx)
    if _shim_dir is not None:
        bin_dirs.insert(0, str(_shim_dir))
    existing_path = env.get("PATH", "")
    env["PATH"] = os.pathsep.join(bin_dirs + ([existing_path] if existing_path else []))

    # Ensure shared-library dependencies installed in the prefix are
    # discoverable at build time.  Build steps may invoke tools (e.g.
    # gRPC running protoc) that link against shared libs from earlier
    # recipes -- including build-closure tools living in the build prefix.
    lib_dirs = [
        str((ctx.prefix / "lib").resolve()),
        str((ctx.install_dir / "lib").resolve()),
    ]
    _bp_lib = str((build_prefix / "lib").resolve())
    if _bp_lib not in lib_dirs:
        lib_dirs.insert(0, _bp_lib)
    if sys.platform == "darwin":
        _macos_fallback_lib_path(env, lib_dirs)
    elif ctx.platform not in ("wasm", "wasm-mt"):
        # Not always LD_LIBRARY_PATH: Haiku's runtime_loader reads LIBRARY_PATH
        # and ignores LD_LIBRARY_PATH outright, so the wrong name here would
        # leave the prefix's shared libs invisible to every build step.
        lib_var = lib_path_var(ctx.platform)
        existing = env.get(lib_var, "")
        env[lib_var] = ":".join(lib_dirs + ([existing] if existing else []))

    # Merge matrix-entry env overrides
    env.update(matrix.env)
    return env


def _find_patchelf(*prefixes: Path | None) -> str | None:
    """Find patchelf, preferring a cvcpkg-built copy under *prefixes*.

    Packaging rewrites installed ``.so`` RPATHs to ``$ORIGIN`` with patchelf
    (see :func:`_patch_elf_rpath`).  For the self-hosting goal — cvcpkg
    bootstraps all of its own build tooling — prefer the ``patchelf`` that
    cvcpkg built into the build/deps prefix (its ``bin/`` is populated when the
    ``patchelf`` recipe is bootstrapped as a host tool, see
    :func:`_bootstrap_host_tools`) over a system install.  Each prefix's
    ``bin/patchelf`` is tried in order; falls back to ``PATH`` otherwise.

    ``_patch_elf_rpath`` runs in the cvcpkg parent process, whose ``PATH``
    does not include the build prefix's ``bin`` (only the build *subprocess*
    gets that, via ``_build_env``), so the prefix must be probed explicitly.

    Returns the resolved patchelf path, or ``None`` when none is available.
    """
    for prefix in prefixes:
        if prefix is None:
            continue
        candidate = prefix / "bin" / "patchelf"
        if candidate.is_file():
            return str(candidate)
    return shutil.which("patchelf")


# ELF platforms whose run-time linker expands ``$ORIGIN`` in RPATH, so the
# $ORIGIN rewrite in _patch_elf_rpath makes their shared bundles relocatable.
# OpenBSD is deliberately excluded: its ld.so does not implement $ORIGIN, so the
# rewrite would be silently ignored.  OpenBSD relocation happens INSTEAD at
# install time — once the destination prefix is concrete — by baking an ABSOLUTE
# RPATH pointing at the merged <prefix>/lib into every ELF object (see
# _patch_elf_rpath_absolute, called from cli/_install.py). macOS/Windows are
# handled separately (install_name / PATH-relative DLLs).
# Haiku qualifies too: its images are plain ELF, its runtime_loader honours
# DT_RPATH/DT_RUNPATH and expands $ORIGIN, and HaikuPorts ships the same
# patchelf 0.18.0 this rewrite drives.
_ELF_RPATH_PLATFORMS = frozenset({"linux", "freebsd", "netbsd", "haiku"})


def _uses_dt_rpath(obj: Path) -> bool:
    """True when ELF object *obj* has a DT_RPATH (and no DT_RUNPATH).

    ``patchelf --set-rpath`` turns a DT_RPATH into a DT_RUNPATH unless it is
    given ``--force-rpath``, and the two differ in what wins: DT_RPATH is
    searched before ``LD_LIBRARY_PATH``, DT_RUNPATH after it.  A prebuilt tree
    that relies on that order has to keep it: recipes/libreoffice makes its
    objects DT_RPATH so that LibreOffice's bundled libpython3.13 is not
    replaced by a prefix's (cvcpkg's activate script puts the prefix's lib/ on
    ``LD_LIBRARY_PATH``), which made soffice throw std::bad_alloc in pyuno.
    """
    link = _linkage.read_linkage(obj)
    return bool(link is not None and link.format == "elf" and link.dt_rpath)


def _patch_elf_rpath(
    install_dir: Path,
    patchelf: str | None = None,
    keep: Callable[[Path], bool] = lambda _p: False,
) -> None:
    """Prepend ``$ORIGIN`` to the RPATH of shared libraries in *install_dir*.

    This makes ELF shared-library bundles relocatable without requiring
    LD_LIBRARY_PATH at runtime.  Applies to Linux AND the ELF BSDs whose
    run-time linker expands ``$ORIGIN`` (FreeBSD/GhostBSD, NetBSD,
    DragonflyBSD) — see ``_ELF_RPATH_PLATFORMS``.  Only runs when patchelf is
    available; silently skips otherwise.

    *patchelf* is the resolved patchelf binary to use — callers pass the
    cvcpkg-built one (via :func:`_find_patchelf`) so packaging does not depend
    on a system install.  When ``None`` it is looked up on ``PATH``.

    Crucially it PRESERVES any pre-existing ``$ORIGIN``-relative RPATH
    entries rather than clobbering them.  Python wheels bundle their native
    dependencies in a sibling directory and point at it with an RPATH like
    ``$ORIGIN/../../numpy.libs`` (numpy's OpenBLAS, scipy's libgfortran, …);
    the old blind ``--remove-rpath`` + ``--set-rpath $ORIGIN`` destroyed that
    link, so the bundled ``libscipy_openblas*.so`` became unreachable and
    ``import numpy`` failed with "cannot open shared object file".  Absolute
    (build-temp) RPATH entries are still dropped — only relocatable
    ``$ORIGIN``-relative ones are kept.  A DT_RPATH stays a DT_RPATH
    (:func:`_uses_dt_rpath`).  A file *keep* names is left alone
    (``package.keep_unmodified``, see :func:`_kept_unmodified`).
    """
    if patchelf is None:
        patchelf = shutil.which("patchelf")
    if not patchelf:
        return
    lib_dir = install_dir / "lib"
    if not lib_dir.is_dir():
        return
    for so in lib_dir.rglob("*.so*"):
        if not so.is_file() or so.is_symlink() or keep(so):
            continue
        existing = subprocess.run(
            [patchelf, "--print-rpath", str(so)],
            capture_output=True,
            text=True,
        ).stdout.strip()
        # Keep only relocatable ($ORIGIN-relative) entries, drop bare $ORIGIN
        # (re-added first) and any absolute build-temp paths.
        kept = [e for e in existing.split(":") if e.startswith("$ORIGIN") and e != "$ORIGIN"]
        new_rpath = ":".join(["$ORIGIN", *kept])
        cmd = [patchelf, "--set-rpath", new_rpath]
        if _uses_dt_rpath(so):
            cmd.append("--force-rpath")
        subprocess.run([*cmd, str(so)], capture_output=True)


def _patch_elf_rpath_absolute(
    prefix: Path, lib_dirs: Sequence[Path], patchelf: str | None = None
) -> int:
    """Bake an ABSOLUTE RPATH of *lib_dirs* into every ELF object under *prefix*.

    OpenBSD relocation.  Its ld.so does not expand ``$ORIGIN`` (so the build-time
    :func:`_patch_elf_rpath` rewrite is inert there and OpenBSD is excluded from
    ``_ELF_RPATH_PLATFORMS``).  The only way an *installed* OpenBSD bundle can
    resolve its own — possibly multi-hop — native chains (e.g. an h5py extension
    → ``libhdf5`` → ``libz``, all merged into ``<prefix>/lib``) without the
    caller exporting ``LD_LIBRARY_PATH`` is an absolute RPATH pointing at that
    merged lib dir.  That path only becomes concrete at install time, so this
    runs from the installer, not from :func:`run_build`.

    Covers shared objects (``lib/**/*.so*``, including the Python extensions
    under ``lib/pythonX.Y/site-packages``) AND executables (``bin/*``) — a bare
    ``<prefix>/bin/python`` must itself find ``<prefix>/lib/libpython*.so``.
    Pre-existing ABSOLUTE RPATH entries that still resolve *inside* ``prefix``
    are preserved (e.g. a wheel's bundled sibling-lib dir); ``$ORIGIN`` entries
    (inert here) and dead build-temp absolutes are dropped.

    *patchelf* is the resolved binary (callers pass :func:`_find_patchelf`'s
    result).  Returns the number of objects patched; a no-op returning 0 when
    patchelf is unavailable or no *lib_dirs* exist.  Idempotent: re-running (as
    a later ``install`` merges more into the prefix) re-stamps the same RPATH.
    """
    if not patchelf:
        return 0
    lib_dirs = [d for d in lib_dirs if d.is_dir()]
    if not lib_dirs:
        return 0
    prefix_str = str(prefix.resolve())
    base = [str(d.resolve()) for d in lib_dirs]

    objs: list[Path] = []
    for name in ("lib", "lib64"):
        d = prefix / name
        if d.is_dir():
            objs.extend(p for p in d.rglob("*.so*") if p.is_file() and not p.is_symlink())
    bindir = prefix / "bin"
    if bindir.is_dir():
        objs.extend(p for p in bindir.iterdir() if p.is_file() and not p.is_symlink())

    patched = 0
    for obj in objs:
        printed = subprocess.run(
            [patchelf, "--print-rpath", str(obj)], capture_output=True, text=True
        )
        if printed.returncode != 0:
            # Not an ELF object patchelf groks (a shell script in bin/, a data
            # file matching *.so* by name) — skip quietly.
            continue
        # Keep absolute entries that still point INTO this prefix (bundled
        # sibling libs); drop $ORIGIN (openbsd ignores it) and stale paths.
        kept = [
            e
            for e in printed.stdout.strip().split(":")
            if e
            and not e.startswith("$ORIGIN")
            and e not in base
            and e.startswith(prefix_str)
            and Path(e).is_dir()
        ]
        cmd = [patchelf, "--set-rpath", ":".join([*base, *kept])]
        if _uses_dt_rpath(obj):
            cmd.append("--force-rpath")
        result = subprocess.run([*cmd, str(obj)], capture_output=True)
        if result.returncode == 0:
            patched += 1
    return patched


def _relocated_entries(
    obj: Path,
    root: Path,
    entries: Sequence[str],
    temp_prefixes: Sequence[Path | str | None],
    origin: str | None,
) -> list[str]:
    """*entries* (RPATH / LC_RPATH) with every path into the build machine fixed.

    An entry inside one of *temp_prefixes* (the deps / build-tool / install
    prefixes of this build) names a directory the installed prefix also has --
    a bundle and its dependencies are merged flat into one prefix -- so it
    becomes *origin* plus the path from *obj*'s directory to that directory
    under *root*: ``<deps-prefix>/lib`` seen from ``bin/cmake`` is
    ``$ORIGIN/../lib``.  With *origin* None (OpenBSD: no ``$ORIGIN``; the
    installer bakes an absolute RPATH) such an entry is dropped instead.  Any
    other builder path (another job's scratch dir, a CI workspace, /tmp) exists
    on no machine the bundle is installed on and is dropped too.  Loader-
    relative entries and system directories are kept, in their original order.
    """
    prefixes = [p for p in temp_prefixes if p]
    out: list[str] = []
    for e in entries:
        if not e:
            continue
        if _linkage.is_relative_entry(e) or not e.startswith("/"):
            out.append(e)
            continue
        rel = _linkage.relative_to_prefixes(e, prefixes)
        if rel is not None:
            if origin is not None:
                r = os.path.relpath(root / rel, obj.parent).replace(os.sep, "/")
                out.append(origin if r == "." else f"{origin}/{r}")
            continue
        if _linkage.builder_path_reason(e) is None:
            out.append(e)
    return list(dict.fromkeys(out))


def _writable(path: Path) -> int | None:
    """Make *path* user-writable for an in-place edit; return the mode to restore.

    Installed binaries and libraries are often 0555/0444 (openssl, perl), and
    both patchelf and install_name_tool rewrite the file in place.
    """
    mode = path.stat().st_mode
    if mode & stat.S_IWUSR:
        return None
    path.chmod(mode | stat.S_IWUSR)
    return mode


def _relativize_elf_needed(
    install_dir: Path,
    temp_prefixes: Sequence[Path | str | None],
    keep: Callable[[Path], bool] = lambda _p: False,
) -> None:
    """Make every NEEDED that names a library by this build's scratch path a bare name.

    A dependency without a DT_SONAME (all of OpenBSD's) that the link line
    named by absolute path -- meson does -- is NEEDED by that path:
    xkbcommon-x11 on OpenBSD NEEDED ``<job prefix>/lib/libxcb.so.2.0`` and
    failed the pack-time gate (dev fleet, 2026-10-19).  The bare name resolves
    through the RPATH this pass sets, like every other dependency.  See
    :func:`cvcpkg.linkage.relativize_elf_needed`.  A file *keep* names is left
    alone (``package.keep_unmodified``).
    """
    roots = [str(p).rstrip("/") + "/" for p in temp_prefixes if p]
    roots += [str(Path(p).resolve()).rstrip("/") + "/" for p in temp_prefixes if p]
    for obj, link in _linkage.iter_objects(install_dir):
        if link.format != "elf" or not any(n.startswith("/") for n in link.needed):
            continue
        if keep(obj):
            continue
        restore = _writable(obj)
        try:
            changed = _linkage.relativize_elf_needed(obj, under=roots)
        finally:
            if restore is not None:
                obj.chmod(restore)
        rel = obj.relative_to(install_dir).as_posix()
        for old in changed:
            print(f"cvcpkg: relocated {rel}: NEEDED {old} -> {old.rsplit('/', 1)[1]}")


def _scrub_elf_rpaths(
    install_dir: Path,
    temp_prefixes: Sequence[Path | str | None],
    patchelf: str | None,
    *,
    platform: str,
    skip: Callable[[Path], bool] = lambda _p: False,
) -> None:
    """Rewrite builder paths out of the RPATH of every ELF object in *install_dir*.

    :func:`_patch_elf_rpath` only ever covered ``lib/**/*.so*`` of shared
    builds, so executables kept whatever their link line baked in: cmake's
    bin/{cmake,ctest,cpack} shipped RUNPATH
    ``/tmp/cvcpkg-builder/cvcpkg-job-cmake-.../lib`` for six revisions, and
    bin/curl its job's ``install/lib``.  Those programs then only started where
    ``LD_LIBRARY_PATH`` happened to name the prefix.  This covers every other
    ELF object (*skip* names the ones :func:`_patch_elf_rpath` already owns),
    for static builds as well: see :func:`_relocated_entries` for the mapping.

    Objects are only touched when their RPATH actually changes.  The new value
    is written over the old string in place (:func:`cvcpkg.linkage.
    rewrite_elf_rpath`) -- it is nearly always shorter, a long scratch path
    becoming ``$ORIGIN/../lib`` -- so no tool is needed and no segment is
    added; an emptied RPATH stays as an empty search path.  Only a value that
    would GROW falls back to *patchelf*, and never on NetBSD, whose ld.elf_so
    refuses the third PT_LOAD that growing ``.dynstr`` produces (see
    recipes/curl).  Whatever is left is reported by the pack-time gate
    (:func:`check_relocatable`), so a refused edit fails the pack instead of
    shipping.
    """
    origin = None if platform == "openbsd" else "$ORIGIN"
    for obj, link in _linkage.iter_objects(install_dir):
        if link.format != "elf" or not link.rpaths or skip(obj):
            continue
        new = _relocated_entries(obj, install_dir, link.rpaths, temp_prefixes, origin)
        if new == list(link.rpaths):
            continue
        old_s, new_s = ":".join(link.rpaths), ":".join(new)
        rel = obj.relative_to(install_dir).as_posix()
        restore = _writable(obj)
        try:
            done = _linkage.rewrite_elf_rpath(obj, new_s)
            if not done and patchelf and platform != "netbsd":
                cmd = [patchelf, "--set-rpath", new_s]
                if link.dt_rpath:
                    cmd.append("--force-rpath")  # keep DT_RPATH semantics
                done = subprocess.run([*cmd, str(obj)], capture_output=True).returncode == 0
        finally:
            if restore is not None:
                obj.chmod(restore)
        if done:
            print(f"cvcpkg: relocated {rel}: RPATH {old_s} -> {new_s or '<none>'}")
        else:
            print(f"cvcpkg: WARNING: could not rewrite {rel} RPATH {old_s} -> {new_s}")


def _load_manifest(path: Path) -> dict[str, Any] | None:
    """The installed manifest at *path*, or ``None`` if it is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.load(f, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _dep_manifest(prefixes: Sequence[Path], name: str) -> dict[str, Any] | None:
    """The manifest dependency *name* installed into one of *prefixes*.

    Looked up at ``share/libcvc-deps/<name>/manifest.yaml``, then among the
    other installed manifests for one whose bundle provides *name*.  ``None``
    when there is none -- the flat ``share/libcvc-deps/manifest.yaml`` of
    older bundles is clobbered by whichever extracted last, so it names
    nothing reliably.
    """
    for prefix in prefixes:
        data = _load_manifest(prefix / "share" / "libcvc-deps" / name / "manifest.yaml")
        if data is not None:
            return data
    for prefix in prefixes:
        for path in sorted((prefix / "share" / "libcvc-deps").glob("*/manifest.yaml")):
            data = _load_manifest(path)
            if data is None:
                continue
            provides = data.get("provides") or (data.get("contents") or {}).get("provides") or []
            if name in provides:
                return data
    return None


def _required_names(entries: Iterable[Any]) -> list[str]:
    """Package names in a ``dependencies.required`` list: ``{name: ...}``
    entries, or the ``[org/]name`` strings of older manifests."""
    names: list[str] = []
    for d in entries:
        name = d.get("name") if isinstance(d, dict) else str(d).rsplit("/", 1)[-1]
        if name:
            names.append(str(name))
    return names


def _runtime_dep_libraries(
    dep_prefixes: Sequence[Path | None],
    required: Sequence[str] | None,
    unlisted: list[str] | None = None,
) -> dict[str, set[str]]:
    """The shared libraries a bundle's runtime dependencies install, by name.

    What the reach pass (:func:`_complete_elf_rpaths`) and the pack-time gate
    (:func:`check_relocatable`) count as shipped beside the bundle.  A builder
    job, like ``pack --prefix``, installs a recipe's build AND runtime
    dependencies into one deps prefix, but only the runtime closure is
    installed next to the bundle: indexing the whole prefix gave gcc-runtime's
    libgfortran a ``$ORIGIN/../lib64`` entry, because its gfortran build
    dependency keeps libgcc_s.so.1 there -- a directory no consumer has, for a
    library the host provides.

    The closure starts at *required* (the names in the bundle's
    ``dependencies.required``) and follows each dependency's installed
    manifest: its ``dependencies.required``, and its ``contents.files`` for
    what it installed.  When the closure cannot be told apart -- *required* is
    ``None``, or a dependency in it has no manifest in *dep_prefixes* (a bundle
    from before per-bundle manifests, or one ``build-all`` merged in without
    one) -- every library in *dep_prefixes* counts, as it did before.

    A dependency whose manifest lists no files at all -- the one ``cvcpkg
    install`` writes for a bundle that carried none (``meta.synthesized``) --
    adds nothing; *unlisted*, when given, collects the names of those.
    """
    prefixes = [Path(p) for p in dep_prefixes if p]
    if not prefixes:
        return {}
    if required is None:
        return _linkage.library_index(prefixes)
    files: list[str] = []
    seen: set[str] = set()
    queue = list(required)
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        manifest = _dep_manifest(prefixes, name)
        if manifest is None:
            print(
                f"cvcpkg: runtime dependency {name} has no installed manifest; every "
                "library in the deps prefix counts as shipped"
            )
            return _linkage.library_index(prefixes)
        listed = (manifest.get("contents") or {}).get("files")
        if listed is None and unlisted is not None:
            unlisted.append(name)
        files.extend(str(f) for f in listed or [])
        queue.extend(_required_names((manifest.get("dependencies") or {}).get("required") or []))
    return _linkage.index_files(files)


def _listed_files(dep_prefixes: Sequence[Path | None]) -> dict[str, list[str]]:
    """Each package's files, by name, as its installed manifest in
    *dep_prefixes* lists them; a manifest that lists none is left out."""
    out: dict[str, list[str]] = {}
    for prefix in (Path(p) for p in dep_prefixes if p):
        for path in sorted((prefix / "share" / "libcvc-deps").glob("*/manifest.yaml")):
            data = _load_manifest(path) or {}
            files = (data.get("contents") or {}).get("files")
            if files is not None:
                pkg = str((data.get("bundle") or {}).get("name") or path.parent.name)
                out.setdefault(pkg, []).extend(str(f) for f in files)
    return out


def _unlisted_libraries(
    prefix_libs: Mapping[str, Iterable[str]], listed: Mapping[str, Iterable[str]]
) -> dict[str, set[str]]:
    """The libraries of *prefix_libs* (a deps prefix's :func:`cvcpkg.linkage.
    library_index`) that no package in *listed* (:func:`_listed_files`) lists."""
    owned = {f for files in listed.values() for f in files}
    out: dict[str, set[str]] = {}
    for name, dirs in prefix_libs.items():
        left = {d for d in dirs if posixpath.join(d, name).removeprefix("./") not in owned}
        if left:
            out[name] = left
    return out


def _library_owners(
    listed: Mapping[str, Iterable[str]], names: Iterable[str]
) -> dict[str, list[str]]:
    """The packages in *listed* (:func:`_listed_files`) that list a file named
    one of *names* -- who put an undeclared library in the build prefix."""
    wanted = set(names)
    owners: dict[str, set[str]] = {}
    for pkg, files in listed.items():
        for f in files:
            if (name := f.rpartition("/")[2]) in wanted:
                owners.setdefault(name, set()).add(pkg)
    return {name: sorted(pkgs) for name, pkgs in owners.items()}


def _complete_elf_rpaths(
    install_dir: Path,
    dep_libs: Mapping[str, Iterable[str]],
    patchelf: str | None,
    keep: Callable[[Path], bool] = lambda _p: False,
) -> None:
    """Give every ELF object the ``$ORIGIN`` entries its shipped libraries need.

    A NEEDED library that this bundle, or one of its runtime dependencies
    (*dep_libs*, see :func:`_runtime_dep_libraries`), ships is only loaded
    from the installed prefix if the object's RUNPATH reaches the directory it
    lands in; otherwise the loader takes whatever copy the host has (openssl
    +cvc.6's bin/openssl, built with no RPATH, loaded the distro's
    libssl.so.3) or fails.  For each such library this appends
    ``$ORIGIN/<path from the object to it>`` -- ``$ORIGIN/../lib`` from bin/,
    ``$ORIGIN/..`` from lib/engines-3/.

    Appending grows the RPATH string, so this needs *patchelf* and runs only
    where ``cvcpkg.linkage.REACH_PLATFORMS`` says growing is safe (linux).  The
    pack-time gate reports whatever is still unreachable.  An object *keep*
    names is left alone (``package.keep_unmodified``), though it still counts
    as a home for the libraries other objects need.
    """
    index = _linkage.library_index([install_dir], dep_libs)
    for obj, link in _linkage.iter_objects(install_dir):
        if link.format != "elf" or keep(obj):
            continue
        rel_dir = obj.parent.relative_to(install_dir).as_posix()
        added: list[str] = []
        for _name, homes in _linkage.unreachable_libs(rel_dir, link, index):
            r = posixpath.relpath(homes[0], rel_dir)
            entry = "$ORIGIN" if r == "." else f"$ORIGIN/{r}"
            if entry not in added:
                added.append(entry)
        if not added:
            continue
        old_s = ":".join(link.rpaths)
        new_s = ":".join([*link.rpaths, *added])
        rel = obj.relative_to(install_dir).as_posix()
        done = False
        if patchelf:
            cmd = [patchelf, "--set-rpath", new_s]
            if link.dt_rpath:
                cmd.append("--force-rpath")  # keep DT_RPATH semantics
            restore = _writable(obj)
            try:
                done = subprocess.run([*cmd, str(obj)], capture_output=True).returncode == 0
            finally:
                if restore is not None:
                    obj.chmod(restore)
        if done:
            print(f"cvcpkg: relocated {rel}: RPATH {old_s or '<none>'} -> {new_s}")
        else:
            print(f"cvcpkg: WARNING: could not add {':'.join(added)} to {rel}'s RPATH")


def _rpath_id_names(obj: Path, soname: str | None) -> bool:
    """True when the install name *soname* already names *obj* through ``@rpath``.

    That is ``@rpath/<obj's leaf>``, or ``@rpath/<alias>`` where ``<alias>``
    beside *obj* is a symlink resolving to it.  The second is the Mach-O
    analog of an ELF SONAME: luajit names libluajit-5.1.2.1.<rel>.dylib
    ``@rpath/libluajit-5.1.2.dylib`` so consumers record the compatibility
    name, and its test checks for exactly that.  Rewriting such an id to the
    full-version leaf still loads, but breaks that contract.
    """
    if not soname or not soname.startswith("@rpath/"):
        return False
    leaf = soname[len("@rpath/") :]
    if leaf == obj.name:
        return True
    if not leaf or "/" in leaf:
        return False
    alias = obj.parent / leaf
    try:
        return alias.is_symlink() and alias.resolve() == obj.resolve()
    except OSError:
        return False


def _patch_macos_install_names(
    install_dir: Path,
    dep_prefixes: Sequence[Path | None] = (),
    temp_prefixes: Sequence[Path | str | None] = (),
    keep: Callable[[Path], bool] = lambda _p: False,
) -> None:
    """Make every Mach-O object in *install_dir* load its libraries via ``@rpath``.

    The macOS analog of :func:`_patch_elf_rpath` + :func:`_scrub_elf_rpaths`.
    autotools/libtool builds (e.g. ImageMagick) bake the absolute build-temp
    install prefix into a dylib's own install name (``LC_ID_DYLIB``) and into
    its references to sibling dylibs (``LC_LOAD_DYLIB``); a program linked
    against a DEPENDENCY whose id was such a path records it too (cmake +cvc.1
    loaded ``/private/var/folders/.../cvcpkg-curl-.../install/lib/libcurl.4.dylib``,
    grpc its libssl/libcrypto); and CMake's link-path RPATH adds the job's deps
    prefix as an absolute ``LC_RPATH`` (cmake +cvc.5:
    ``/Users/runner/work/.../prefix/lib``).  Once the bundle is unpacked
    elsewhere none of those paths exist and dyld aborts ("Library not loaded").

    For every executable, dylib and bundle under *install_dir* (not just lib/ --
    bin/ is where cmake, curl and openssl were left broken) it:

    * sets each ``lib/**/*.dylib``'s id to ``@rpath/<leaf>`` and gives it a
      ``@loader_path`` RPATH so it finds its siblings (the ``$ORIGIN`` analog).
      An id that is already ``@rpath/<name>``, where ``<name>`` beside the
      dylib is the dylib itself (a compatibility symlink), is kept: see
      :func:`_rpath_id_names`;
    * rewrites an absolute reference to a dylib that this bundle ships, or that
      a dependency installed in *dep_prefixes* ships, to ``@rpath/<leaf>`` --
      both end up in the same flat prefix;
    * maps an ``LC_RPATH`` inside *temp_prefixes* to the ``@loader_path``-
      relative equivalent and deletes any other builder-path ``LC_RPATH``
      (see :func:`_relocated_entries`);
    * adds the ``@loader_path``-relative RPATH each ``@rpath`` reference needs
      to resolve in the installed prefix (``@loader_path/../lib`` from bin/).

    System references (/usr/lib, /System) are left alone.  A modified file is
    re-signed ad hoc: arm64 refuses to run a binary whose signature the edit
    invalidated.  An object *keep* names is neither rewritten nor re-signed
    (``package.keep_unmodified``).  Only runs where ``install_name_tool``
    exists (any macOS host).
    """
    install_name_tool = shutil.which("install_name_tool")
    if not install_name_tool:
        return
    codesign = shutil.which("codesign")
    lib_dir = install_dir / "lib"

    # Where each dylib leaf lives, relative to the prefix root: in a dependency
    # first, then this bundle, so the bundle's own copy wins.
    homes: dict[str, str] = {}
    for root in [*(p for p in dep_prefixes if p), install_dir]:
        root_lib = Path(root) / "lib"
        if root_lib.is_dir():
            for d in root_lib.rglob("*.dylib"):
                homes[d.name] = d.parent.relative_to(root).as_posix()

    def resolves_to(entry: str, obj: Path, executable: bool) -> Path | None:
        for token in ("@loader_path", "@executable_path" if executable else None):
            if token and (entry == token or entry.startswith(token + "/")):
                return Path(os.path.normpath(obj.parent / entry[len(token) :].lstrip("/")))
        return None

    for obj, link in _linkage.iter_objects(install_dir):
        if link.format != "macho" or keep(obj):
            continue
        args: list[str] = []
        in_lib = obj.suffix == ".dylib" and lib_dir in obj.parents
        if in_lib and link.kind == "shared" and not _rpath_id_names(obj, link.soname):
            args += ["-id", f"@rpath/{obj.name}"]

        need_dirs: list[str] = []
        for ref in link.needed:
            leaf = ref.rsplit("/", 1)[-1]
            if leaf not in homes:
                continue
            if ref.startswith("/") and not ref.startswith(_linkage.MACOS_SYSTEM_ROOTS):
                args += ["-change", ref, f"@rpath/{leaf}"]
            elif not ref.startswith("@rpath/"):
                continue
            need_dirs.append(homes[leaf])

        final = _relocated_entries(obj, install_dir, link.rpaths, temp_prefixes, "@loader_path")
        executable = link.kind == "executable"
        reached = {resolves_to(e, obj, executable) for e in final}
        wanted = ["."] if in_lib else []
        for d in [*wanted, *dict.fromkeys(need_dirs)]:
            target = obj.parent if d == "." else Path(os.path.normpath(install_dir / d))
            if target in reached:
                continue
            r = os.path.relpath(target, obj.parent).replace(os.sep, "/")
            final.append("@loader_path" if r == "." else f"@loader_path/{r}")
            reached.add(target)
        for e in link.rpaths:
            if e not in final:
                args += ["-delete_rpath", e]
        for e in final:
            if e not in link.rpaths:
                args += ["-add_rpath", e]
        if not args:
            continue

        rel = obj.relative_to(install_dir).as_posix()
        restore = _writable(obj)
        result = subprocess.run(
            [install_name_tool, *args, str(obj)], capture_output=True, text=True
        )
        if result.returncode != 0:
            print(
                f"cvcpkg: WARNING: install_name_tool could not rewrite {rel}: {result.stderr.strip()}"
            )
        elif codesign:
            subprocess.run(
                [
                    codesign,
                    "--force",
                    "--sign",
                    "-",
                    "--preserve-metadata=entitlements,requirements,flags,runtime",
                    str(obj),
                ],
                capture_output=True,
            )
        if restore is not None:
            obj.chmod(restore)
        if result.returncode == 0:
            print(f"cvcpkg: relocated {rel}: {' '.join(args)}")


def _merge_libdata_pkgconfig(install_dir: Path) -> None:
    """Move ``libdata/pkgconfig`` (FreeBSD's .pc directory) into ``lib/pkgconfig``.

    meson's pkgconfig module installs .pc files to ``<prefix>/libdata/pkgconfig``
    on FreeBSD, and some CMake projects do on every BSD, while cvcpkg's layout,
    every recipe's ``package.files`` and every consumer's PKG_CONFIG_PATH use
    ``lib/pkgconfig``: pixman and harfbuzz built on FreeBSD shipped no .pc at
    the declared path (dev fleet, 2026-10-19).  wayland's build.sh did this move
    by hand; now every build gets it.  Both directories sit two levels below the
    prefix, so a ``${pcfiledir}``-relative .pc still resolves.
    """
    src = install_dir / "libdata" / "pkgconfig"
    if not src.is_dir() or src.is_symlink():
        return
    dest = install_dir / "lib" / "pkgconfig"
    dest.mkdir(parents=True, exist_ok=True)
    for entry in sorted(src.iterdir()):
        target = dest / entry.name
        if target.exists() or target.is_symlink():
            raise BuildError(
                f"{entry.name} is installed to both libdata/pkgconfig and lib/pkgconfig"
            )
        shutil.move(str(entry), str(target))
    src.rmdir()
    libdata = install_dir / "libdata"
    if not any(libdata.iterdir()):
        libdata.rmdir()


def _kept_unmodified(install_dir: Path, globs: Sequence[str]) -> Callable[[Path], bool] | None:
    """The recipe's ``package.keep_unmodified``, as a predicate on installed paths.

    Some vendor binaries must not be edited after the fact.  Mozilla's Linux
    Firefox libraries apply their own packed relocations at load time from
    dynamic tags only Mozilla's code reads (``DT_RELR`` and friends, moved to
    0x8000023-0x8000025); ``patchelf --set-rpath`` grows such a library, moves
    sections it does not know those tags point into, and Firefox then dies
    without a word.  Those libraries need no rewrite anyway: Firefox loads its
    own dependencies by absolute path before libxul.

    Each glob is relative to the install tree (``libexec/firefox-esr/**``); one
    that names a directory keeps everything under it.  The relocation passes
    skip what it matches, and the pack-time gate still checks it.  ``None``
    when the recipe keeps nothing, so every other recipe is relocated exactly
    as before.  A glob that matches nothing fails the build, as an unmatched
    ``package.license_files`` entry does.
    """
    if not globs:
        return None
    kept: set[str] = set()
    for pattern in globs:
        hits = {p.relative_to(install_dir).as_posix() for p in install_dir.glob(pattern)}
        if not hits:
            raise BuildError(
                f"package.keep_unmodified: {pattern!r} matches nothing in the install tree"
            )
        kept |= hits

    def keep(path: Path) -> bool:
        try:
            rel = path.relative_to(install_dir)
        except ValueError:
            return False
        return any(p.as_posix() in kept for p in (rel, *rel.parents) if p.parts)

    return keep


def _make_relocatable(ctx: BuildContext) -> None:
    """Rewrite the installed tree so the bundle runs from any install prefix.

    Consumers must load the libraries without LD_LIBRARY_PATH/DYLD_* —
    ``$ORIGIN`` RPATH on ELF (Linux + the ``$ORIGIN``-honouring BSDs + Haiku),
    ``@rpath`` install names on macOS.  (Windows resolves DLLs from the prefix
    bin dir on PATH, so it needs no rewrite.)  On ELF, prefer cvcpkg's own
    patchelf (bootstrapped into the build prefix as a host tool) over a system
    install, so packaging is self-hosting — see _find_patchelf and
    _bootstrap_host_tools.

    The shared-library rewrites (``lib/`` ids and ``$ORIGIN``) are for shared
    builds; removing builder paths from executables applies to static builds
    too — cmake's static +cvc.1 shipped the same job-prefix RUNPATH as its
    shared one.  Whatever this pass cannot fix fails the pack-time gate in
    :func:`stage_bundle`.

    Split out of :func:`run_build` because it has to run for DELEGATED builds
    too, and those return early.

    Files the recipe lists in ``package.keep_unmodified`` are left exactly as
    the build script staged them (see :func:`_kept_unmodified`).
    """
    temp_prefixes = (ctx.prefix, ctx.build_prefix, ctx.host_prefix, ctx.install_dir)
    shared = ctx.link == "shared"
    keep = _kept_unmodified(ctx.install_dir, ctx.recipe.keep_unmodified)
    kw: dict[str, Any] = {"keep": keep} if keep else {}
    if ctx.platform == "macos":
        _patch_macos_install_names(ctx.install_dir, (ctx.prefix,), temp_prefixes, **kw)
    elif platform_family(ctx.platform) in _ELF_RPATH_PLATFORMS or ctx.platform == "openbsd":
        patchelf = _find_patchelf(ctx.build_prefix, ctx.prefix)
        # The $ORIGIN pass prepends $ORIGIN with patchelf, which always grows
        # .dynstr and so adds a PT_LOAD -- and NetBSD's ld.elf_so refuses that
        # object ("wrong number of segments (3 != 2)": python312 cvc.14's _ssl
        # on the dev registry, 2026-10-16).  So it runs only where patchelf may
        # grow objects and one is found; otherwise lib/**/*.so* is left to the
        # scrub below, which rewrites in place, never grows, and needs no tool
        # (without that, a NetBSD builder with no patchelf packed readline with
        # its scratch-prefix RPATH and the pack-time gate failed it).
        lib_pass = (
            shared
            and platform_family(ctx.platform) in _ELF_RPATH_PLATFORMS
            and ctx.platform != "netbsd"
            and patchelf is not None
        )
        if lib_pass:
            _patch_elf_rpath(ctx.install_dir, patchelf, **kw)
        _relativize_elf_needed(ctx.install_dir, temp_prefixes, **kw)
        lib_dir = ctx.install_dir / "lib"
        _scrub_elf_rpaths(
            ctx.install_dir,
            temp_prefixes,
            patchelf,
            platform=ctx.platform,
            # _patch_elf_rpath already owns lib/**/*.so* (its own $ORIGIN rule).
            skip=lambda p: (
                (lib_pass and ".so" in p.name and lib_dir in p.parents)
                or (keep is not None and keep(p))
            ),
        )
        if ctx.platform in _linkage.REACH_PLATFORMS:
            required = _required_names(runtime_dependencies(ctx.recipe, ctx.platform))
            dep_libs = _runtime_dep_libraries((ctx.prefix,), required)
            _complete_elf_rpaths(ctx.install_dir, dep_libs, patchelf, **kw)


def run_build(
    ctx: BuildContext,
    log_callback: Callable[[str], None] | None = None,
) -> None:
    """Execute the build script for the given context.

    When *log_callback* is provided, subprocess stdout/stderr is
    captured line-by-line and forwarded to the callback in addition
    to being printed locally.  This enables remote builders to stream
    live build output to the server.
    """
    matrix = _select_matrix_entry(ctx.recipe, ctx.platform, ctx.host_platform)
    script = ctx.recipe.recipe_dir / matrix.script

    if not script.is_file():
        raise BuildError(f"Build script not found: {script}")

    # Windows-target cross builds from a WSL builder are delegated to
    # the Windows host through interop (the host's MSVC toolchain runs
    # the recipe's normal build.ps1) — see cvcpkg.winhost.
    from cvcpkg import winhost

    if winhost.should_delegate(ctx.platform, ctx.host_platform):
        winhost.run_winhost_build(ctx, matrix, script, log_callback=log_callback)
        return

    # Haiku-target builds are delegated over SSH to a Haiku host, because the
    # Haiku toolchain is not on this builder.  See cvcpkg.haikuhost.  Both
    # hooks sit ahead of everything below because the local path would
    # otherwise hand the recipe's Haiku build.sh to the LOCAL toolchain and
    # "succeed" — producing Linux binaries in a haiku/x86_64 package.
    from cvcpkg import haikuhost

    if haikuhost.should_delegate(ctx.platform, ctx.host_platform):
        # run_haiku_build refuses (loudly) when no Haiku host is configured; it
        # never falls back to the local toolchain.
        haikuhost.run_haiku_build(ctx, matrix, script, log_callback=log_callback)
        # The delegated build ends with the install tree copied BACK here, and
        # a non-CMake recipe (no -DCMAKE_INSTALL_RPATH=$ORIGIN) leaves absolute
        # build-tree RPATHs in it, so the bundle is not relocatable until this
        # pass runs.  It runs on the Linux side, over the synced-back tree,
        # because patchelf edits ELF as data rather than executing it and Haiku
        # images are plain ELF64 — so the rewrite is identical wherever it is
        # performed, while staying in ONE place (the same _find_patchelf that
        # every other ELF platform uses) and requiring nothing of the Haiku box.
        # Doing it remotely would instead need patchelf installed there, an
        # extra round trip, and a second copy of this policy.
        # [unverified] patchelf's handling of Haiku-produced ELF has not been
        # exercised against a real Haiku host; _patch_elf_rpath is best-effort
        # (it ignores patchelf failures), so the worst case is the status quo.
        _merge_libdata_pkgconfig(ctx.install_dir)
        _make_relocatable(ctx)
        return

    env = _build_env(ctx, matrix)

    # Determine the interpreter
    if script.suffix == ".sh":
        interpreter = _find_bash()
        cmd = [interpreter, str(script)]
    elif script.suffix == ".ps1":
        cmd = _pwsh_command(script, ctx.prefix, ctx.build_prefix)
    else:
        raise BuildError(f"Unknown script type: {script.suffix}")

    ctx.build_dir.mkdir(parents=True, exist_ok=True)
    ctx.install_dir.mkdir(parents=True, exist_ok=True)

    header = (
        f"cvcpkg: building {ctx.recipe.name} {ctx.recipe.full_version} "
        f"({ctx.platform}/{ctx.config}/{ctx.link})"
    )
    print(header)
    print(f"cvcpkg: script: {script}")
    print(f"cvcpkg: install dir: {ctx.install_dir}")
    if log_callback:
        log_callback(f"{header}\n")
    tmp_warning = _tmpdir_socket_warning(env.get("TMPDIR", "")) if sets_build_tmpdir() else ""
    if tmp_warning:
        print(tmp_warning)
        if log_callback:
            log_callback(f"{tmp_warning}\n")

    if log_callback:
        # Stream output line-by-line so it reaches the server in real time.
        # In the job's process tree when a fleet builder runs it, so the
        # builder can stop the whole build (see cvcpkg.proctree).
        proc = proctree.popen(
            cmd,
            cwd=ctx.build_dir.resolve(),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        _log_flush_bytes = 8192
        buf: list[str] = []
        buf_size = 0
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.decode("utf-8", errors="replace")
            sys.stdout.write(line)
            buf.append(line)
            buf_size += len(line)
            if buf_size >= _log_flush_bytes:
                log_callback("".join(buf))
                buf.clear()
                buf_size = 0
        if buf:
            log_callback("".join(buf))
        returncode = proc.wait()
    else:
        # Local build — let output go straight to terminal.
        result = subprocess.run(
            cmd,
            cwd=ctx.build_dir.resolve(),
            env=env,
        )
        returncode = result.returncode

    if returncode != 0:
        raise BuildError(f"Build script for {ctx.recipe.name} exited with code {returncode}")

    # One .pc directory, lib/pkgconfig, whatever the platform's convention.
    _merge_libdata_pkgconfig(ctx.install_dir)
    # Make shared bundles relocatable: rewrite absolute build-tree paths so
    # consumers load the libraries without LD_LIBRARY_PATH/DYLD_*.
    _make_relocatable(ctx)


# ── Test execution ──────────────────────────────────────────────


# Where the BSDs' package systems put bash.  None of them ships bash in the
# base system, and a builder started from cron (@reboot, the documented BSD
# setup) runs with cron's minimal PATH, which leaves these out.  The env-*.sh
# scripts add them back for the build itself, but bash has to be found before
# any of those scripts can be sourced.
_BASH_FALLBACKS = (
    "/usr/pkg/bin/bash",  # NetBSD (pkgsrc), also SmartOS/illumos pkgsrc
    "/usr/local/bin/bash",  # FreeBSD and OpenBSD packages
    "/bin/bash",
    "/usr/bin/bash",
)

# macOS ships bash 3.2 as /bin/bash.  A newer bash on PATH there is a package
# manager's (Homebrew's /opt/homebrew/bin or /usr/local/bin, MacPorts'
# /opt/local/bin), and running recipe scripts with it made a build depend on
# what the host happened to have installed: macOS CI moves Homebrew aside
# (#182) and so ran /bin/bash, where numpy's and pillow's build.sh died on
# `readarray` (bash 4) with exit 127, while a developer's Mac with Homebrew
# built them fine.  Use the OS's bash on every Mac; recipe scripts stay
# bash-3.2 compatible (tests/unit/test_recipe_scripts_bash32.py).
_MACOS_BASH = "/bin/bash"


def _find_bash() -> str:
    """Find a real bash executable, preferring Git Bash over WSL on Windows.

    macOS always gets the OS's ``/bin/bash`` (see ``_MACOS_BASH``).  Other
    POSIX hosts try PATH first, then the package-system locations in
    ``_BASH_FALLBACKS``, so a builder whose service manager gives it a minimal
    PATH (cron on the BSDs) still finds pkgsrc's or ports' bash."""
    if sys.platform == "darwin" and os.access(_MACOS_BASH, os.X_OK):
        return _MACOS_BASH
    if sys.platform == "win32":
        # On Windows, shutil.which("bash") may return WSL bash which fails
        # if no distro is installed.  Prefer Git-for-Windows bash.
        git_bash = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        )
        if git_bash.is_file():
            return str(git_bash)
    found = shutil.which("bash")
    if found:
        return found
    if sys.platform != "win32":
        for candidate in _BASH_FALLBACKS:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    raise BuildError(
        "bash not found on PATH"
        + ("" if sys.platform == "win32" else f" or in {', '.join(_BASH_FALLBACKS)}")
    )


def _find_pwsh(
    prefix: Path | None = None,
    build_prefix: Path | None = None,
    *,
    script: Path | None = None,
) -> str:
    """Find pwsh 7, preferring a cvcpkg-provided build under the prefixes.

    Windows recipe build scripts are ``#!/usr/bin/env pwsh`` and use
    pwsh-7-only syntax; the Windows Store alias ``pwsh.exe`` is not usable
    non-interactively.  Prefer the pwsh installed by the ``powershell`` cvcpkg
    recipe (declare it as a ``host_tool``): ``--with-deps`` builds host tools
    into *build_prefix*, an install puts it in *prefix*.  So a bare build host
    needs no system pwsh.  Fall back to PATH otherwise.

    Last, on Windows, a *script* that declares ``#Requires -Version 5.1`` runs
    under Windows PowerShell 5.1, which every Windows 10/11 has.  That is how the
    ``powershell`` recipe bootstraps itself on a host with no pwsh 7 at all.
    """
    candidates: list[Path] = []
    for p in dict.fromkeys(x for x in (build_prefix, prefix) if x is not None):
        if sys.platform == "win32":
            candidates += [
                p / "lib" / "powershell" / "pwsh.exe",
                p / "bin" / "pwsh.exe",
            ]
        else:
            candidates.append(p / "bin" / "pwsh")
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which("pwsh")
    if found:
        return found
    if sys.platform == "win32" and script is not None and _runs_on_windows_powershell(script):
        winps = _windows_powershell()
        if winps:
            print(
                f"cvcpkg: pwsh 7 not found; running {script.name} under Windows "
                "PowerShell 5.1 (it declares #Requires -Version 5.1)"
            )
            return winps
    raise BuildError(
        "pwsh 7 not found -- add the 'powershell' recipe as a host_tool, "
        "or install pwsh 7 on PATH"
        + (
            " (a script that runs under Windows PowerShell 5.1 can say so with "
            "'#Requires -Version 5.1')"
            if sys.platform == "win32"
            else ""
        )
    )


# PowerShell's own statements of what a script needs.  ``#Requires -Version``
# is the oldest version it runs on; ``-PSEdition Core`` rules out Windows
# PowerShell whatever the version.
_PS_REQUIRES_VERSION = re.compile(r"^\s*#requires\s+-version\s+(\d+)(?:\.(\d+))?", re.I | re.M)
_PS_REQUIRES_CORE = re.compile(r"^\s*#requires\b.*-psedition\s+core\b", re.I | re.M)


def _runs_on_windows_powershell(script: Path) -> bool:
    """Whether *script* declares that Windows PowerShell 5.1 runs it.

    It does with ``#Requires -Version 5.1`` (or any lower minimum) and no
    ``#Requires -PSEdition Core``.  A script that declares no version is taken
    to need pwsh 7, as cvcpkg's own recipe scripts do.
    """
    try:
        text = script.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if _PS_REQUIRES_CORE.search(text):
        return False
    versions = [
        (int(m.group(1)), int(m.group(2) or 0)) for m in _PS_REQUIRES_VERSION.finditer(text)
    ]
    return bool(versions) and max(versions) <= (5, 1)


def _windows_powershell() -> str | None:
    """Path of Windows PowerShell 5.1's ``powershell.exe``, or None off Windows."""
    if sys.platform != "win32":
        return None
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    exe = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if exe.is_file():
        return str(exe)
    return shutil.which("powershell")


def _pwsh_command(
    script: Path, prefix: Path | None = None, build_prefix: Path | None = None
) -> list[str]:
    """The command line that runs the PowerShell *script* (see ``_find_pwsh``)."""
    interpreter = _find_pwsh(prefix, build_prefix, script=script)
    cmd = [interpreter, "-NoProfile", "-NonInteractive"]
    if interpreter == _windows_powershell():
        # Windows PowerShell's default execution policy on client Windows is
        # Restricted, which refuses every -File script.
        cmd += ["-ExecutionPolicy", "Bypass"]
    return [*cmd, "-File", str(script)]


def run_test(
    ctx: BuildContext,
    *,
    log_callback: Callable[[str], None] | None = None,
) -> None:
    """Run the recipe's test script if one exists."""
    if not ctx.recipe.test_script:
        return
    test_path = ctx.recipe.recipe_dir / ctx.recipe.test_script
    if not test_path.is_file():
        raise BuildError(f"Test script not found: {test_path}")

    # SSH-delegated Haiku builds: the install tree that came back holds Haiku
    # binaries this Linux-side process cannot execute, so running the test
    # script HERE would test nothing (or, worse, test the builder's own Linux
    # tools and pass).  The Haiku host is still reachable, so the test runs
    # where the artifact runs — and refuses loudly if it cannot.
    from cvcpkg import haikuhost as _haikuhost

    if _haikuhost.should_delegate(ctx.platform, ctx.host_platform):
        _haikuhost.run_haiku_test(ctx, test_path, log_callback=log_callback)
        return

    env = _script_base_env()
    test_build_prefix = ctx.build_prefix or ctx.prefix
    env["CVC_PREFIX"] = ctx.install_dir.as_posix()
    env["CVC_INSTALL_DIR"] = ctx.install_dir.as_posix()
    env["CVC_DEPS_PREFIX"] = ctx.prefix.as_posix()
    env["CVC_BUILD_PREFIX"] = test_build_prefix.as_posix()
    if ctx.host_prefix is not None:
        env["CVC_HOST_PREFIX"] = ctx.host_prefix.as_posix()
    else:
        env.pop("CVC_HOST_PREFIX", None)
    env["CVC_PLATFORM"] = platform_family(ctx.platform)
    env["CVC_CATALOG_PLATFORM"] = ctx.platform

    # Mark host-delegated Windows cross builds so test scripts can
    # skip host-only steps (the install tree contains Windows binaries
    # but this test process is running on the Linux side).
    from cvcpkg import winhost as _winhost

    if _winhost.should_delegate(ctx.platform, ctx.host_platform):
        env["CVC_WINHOST"] = "1"

    # Propagate cross-toolchain env vars (CVC_EMSDK_DIR, CVC_WASI_SDK_DIR,
    # etc.) so test scripts can use emcc/node/wasmtime to compile and run
    # cross-compiled test programs.
    if ctx.cross_toolchain_env:
        for var, tpl in ctx.cross_toolchain_env.items():
            env[var] = tpl.replace("${PREFIX}", str(ctx.prefix))

    # Ensure host tools built into the prefix (including cross-toolchain
    # binaries) are on PATH — mirrors _build_env() behaviour.
    #
    # The build prefix has to come first, exactly as it does in _build_env().
    # It was missing here, which meant a HOST TOOL was on PATH while a recipe
    # built and gone by the time its own test ran — so the test silently fell
    # through to whatever the system had. pcre2's test invokes a bare
    # `pkg-config` and got C:\Strawberry\perl\bin\pkg-config (a Perl script)
    # instead of the pkgconf cvcpkg had just staged, then died inside it:
    #
    #     Can't locate Pod/Usage.pm in @INC ... at /c/Strawberry/perl/bin/pkg-config
    #
    # A test that passes only because the machine happens to have a tool is
    # not testing the bundle, so this is worth keeping in lockstep.
    bin_dirs = [
        *(() if ctx.host_prefix is None else ((ctx.host_prefix / "bin").as_posix(),)),
        (test_build_prefix / "bin").as_posix(),
        (ctx.prefix / "bin").as_posix(),
        (ctx.install_dir / "bin").as_posix(),
    ]
    # Deduplicate while preserving order: build_prefix and prefix are the same
    # path when no separation is configured.
    bin_dirs = list(dict.fromkeys(bin_dirs))
    existing_path = env.get("PATH", "")
    env["PATH"] = os.pathsep.join(bin_dirs + ([existing_path] if existing_path else []))

    # Ensure shared-library dependencies (e.g. abseil for protoc) are
    # discoverable at test time.  Include both the component's own lib
    # dir and the shared prefix where dependencies were installed.
    lib_dirs = [
        (ctx.install_dir / "lib").as_posix(),
        (ctx.prefix / "lib").as_posix(),
    ]
    if sys.platform == "darwin":
        _macos_fallback_lib_path(env, lib_dirs)
    else:
        # Haiku reads LIBRARY_PATH, not LD_LIBRARY_PATH — see lib_path_var.
        lib_var = lib_path_var(ctx.platform)
        existing = env.get(lib_var, "")
        env[lib_var] = ":".join(lib_dirs + ([existing] if existing else []))

    bash = _find_bash()
    header = f"cvcpkg: running test for {ctx.recipe.name}"
    print(header)
    if log_callback:
        log_callback(f"{header}\n")

    if log_callback:
        proc = proctree.popen(
            [bash, str(test_path)],
            cwd=ctx.install_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        _log_flush_bytes = 8192
        buf: list[str] = []
        buf_size = 0
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.decode("utf-8", errors="replace")
            sys.stdout.write(line)
            buf.append(line)
            buf_size += len(line)
            if buf_size >= _log_flush_bytes:
                log_callback("".join(buf))
                buf.clear()
                buf_size = 0
        if buf:
            log_callback("".join(buf))
        returncode = proc.wait()
    else:
        returncode = subprocess.run(
            [bash, str(test_path)],
            cwd=ctx.install_dir,
            env=env,
        ).returncode
    if returncode != 0:
        raise BuildError(f"Test for {ctx.recipe.name} failed with code {returncode}")


def resolve_vm_test_image(ctx: BuildContext, image_name: str) -> Any:
    """Locate the image a ``test.vm`` block wants to boot.

    ``image: self`` resolves against the recipe's own STAGED tree — that is the
    whole point: the artifact under test is the one this build just produced,
    not whatever happens to be installed in the shared prefix.  A named image
    (a recipe testing against some other package's guest) resolves against the
    prefix, where its dependency was already installed.
    """
    from cvcpkg import images as _imgs

    candidates = [ctx.install_dir]
    if ctx.prefix != ctx.install_dir:
        candidates.append(ctx.prefix)
    for root in candidates:
        image_dir = root / _imgs.SHARE_DIR / image_name
        if (image_dir / _imgs.IMAGE_DESCRIPTOR).is_file():
            return _imgs.load_image(image_dir)
    looked = ", ".join(str(c / _imgs.SHARE_DIR / image_name) for c in candidates)
    raise BuildError(
        f"test.vm wants to boot image '{image_name}' but no {_imgs.IMAGE_DESCRIPTOR} "
        f"was found in: {looked}"
    )


def run_vm_test(
    ctx: BuildContext,
    *,
    log_callback: Callable[[str], None] | None = None,
) -> None:
    """Run the recipe's ``test.vm`` block, if it has one.

    Boots the just-built image in a throwaway VM and asserts against it.  A
    builder with no hypervisor SKIPS (reported, green); a guest that fails to
    boot or fails the guest-side script raises :class:`BuildError`, which is
    what makes an image recipe self-testing rather than trust-me.  The VM is
    destroyed on every exit path — see :mod:`cvcpkg.vmtest`.
    """
    if not ctx.recipe.vm_test:
        return
    from cvcpkg import vmtest as _vmtest

    def emit(message: str) -> None:
        print(message)
        if log_callback:
            log_callback(f"{message}\n")

    try:
        spec = _vmtest.VmTestSpec.from_dict(ctx.recipe.vm_test)
    except _vmtest.VmTestError as exc:
        raise BuildError(f"{ctx.recipe.name}: invalid test.vm block: {exc}") from exc
    assert spec is not None  # vm_test was non-empty

    image_name = ctx.recipe.name if spec.image == "self" else spec.image
    image = resolve_vm_test_image(ctx, image_name)

    script_path = ctx.recipe.recipe_dir / spec.script if spec.script else None

    try:
        result = _vmtest.run_vm_test(
            spec=spec,
            image=image,
            script_path=script_path,
            log=emit,
        )
    except _vmtest.VmTestError as exc:
        # Setup problems that are the recipe's fault (declared script missing,
        # no importer metadata) — a bug to fix, not an environment to tolerate.
        raise BuildError(f"{ctx.recipe.name}: VM test could not run: {exc}") from exc

    emit(_vmtest.format_result(image_name, result))
    if result.output:
        emit(result.output)
    if result.leaked:
        emit(
            f"cvcpkg: WARNING: the {image_name} test VM or its imported image may not "
            f"have been destroyed — look for INSTANCES and IMAGES named "
            f"{_vmtest.INSTANCE_PREFIX}* (a leaked image is a multi-gigabyte qcow2 "
            f"sitting in the daemon's store, so check both namespaces)"
        )
    if result.status == _vmtest.FAILED:
        raise BuildError(f"VM test for {ctx.recipe.name} failed: {result.reason}")


# ── Manifest generation ────────────────────────────────────────


def _file_list(root: Path) -> list[str]:
    """Recursively list all files under *root* as relative POSIX paths."""
    files = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            files.append(p.relative_to(root).as_posix())
    return files


def _total_size(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def runtime_dependencies(recipe: Recipe, platform: str) -> list[dict[str, str]]:
    """The consumer-facing deps a *platform* bundle of *recipe* records.

    This is the bundle's ``dependencies.required`` and its catalog row's
    ``required_deps`` -- the edges the client resolver walks on install.
    Every publish path must derive them here, so a bundle cannot reach the
    catalog with fewer deps than its own manifest declares.

    Uses ``depends.runtime``, falling back to ``depends.build`` for recipes
    that haven't adopted the runtime/build split yet.  A dep whose
    ``platforms:`` list excludes *platform* is dropped.

    The fallback is kept for recipes outside this repo, where a build-only
    recipe may rely on it for deps it really links, but it is wrong whenever
    the build deps are tools or source packages: published rows recorded
    ``f2c-src``, ``meson`` and ``pyinstaller-cp312`` as runtime deps through
    it.  ``cvcpkg validate`` therefore requires ``depends.runtime`` beside a
    non-empty ``depends.build`` (:func:`falls_back_to_build_deps`), and
    :func:`generate_manifest` warns when a pack still takes the fallback.
    """
    return runtime_dependencies_from_raw(recipe.raw, platform)


def falls_back_to_build_deps(raw: dict[str, Any]) -> bool:
    """True when :func:`runtime_dependencies` would read ``depends.build``.

    That is a recipe with a non-empty ``depends.build`` and no
    ``depends.runtime`` key.  ``runtime: []`` counts as declared: it says the
    package needs nothing at run time.
    """
    depends_block = (raw or {}).get("depends") or {}
    if not isinstance(depends_block, dict):
        return False
    return bool(depends_block.get("build")) and "runtime" not in depends_block


def runtime_dependencies_from_raw(raw: dict[str, Any], platform: str) -> list[dict[str, str]]:
    """:func:`runtime_dependencies` from a parsed recipe.yaml dict.

    For callers that hold a recipe as data rather than a directory --
    scripts/backfill_required_deps.py reads each published version's recipe
    out of git history.
    """
    depends_block = raw.get("depends", {}) or {}
    depends = depends_block.get("runtime", depends_block.get("build", []))

    dep_list = []
    for d in depends:
        if isinstance(d, str):
            # Support "org/name" shorthand in string deps
            if "/" in d:
                dep_org, dep_name = d.split("/", 1)
                dep_list.append({"name": dep_name, "org": dep_org})
            else:
                dep_list.append({"name": d})
        else:
            plats = d.get("platforms")
            if plats and not platform_in(platform, plats):
                continue
            # Don't write platforms into the manifest -- it's platform-specific
            entry: dict[str, str] = {"name": d["name"]}
            if d.get("org"):
                entry["org"] = d["org"]
            if d.get("version"):
                entry["version"] = d["version"]
            dep_list.append(entry)
    return dep_list


def ensure_redistributable(recipe: Recipe) -> None:
    """Refuse to turn a ``redistributable: false`` recipe into a bundle.

    Called up front by every packing entry point, so the refusal comes before
    the build, and again from :func:`generate_manifest`, which every staging
    site goes through, so a new packing path cannot forget it.
    """
    if not recipe.redistributable:
        raise NotRedistributableError(recipe.not_redistributable_reason)


def generate_manifest(
    recipe: Recipe,
    install_dir: Path,
    platform: str,
    arch: str,
    config: str,
    link: str,
    *,
    maintainer: str = "",
    all_recipes: dict[str, Recipe] | None = None,
    org_slug: str = "",
    host_tool: bool | None = None,
) -> dict[str, Any]:
    """Generate a bundle manifest.yaml from the recipe + installed tree.

    When *all_recipes* is provided, ``recipe_sha256`` is a transitive
    dependency chain hash instead of a single-file hash.  This makes the
    hash sensitive to changes anywhere in the dependency tree.

    ``host_tool`` flags the bundle as a build-time host tool in the manifest.
    When left as ``None`` it is derived from the recipe (a recipe that
    declares ``cross_toolchain.target_platforms`` is a host tool); pass an
    explicit bool to override.
    """
    # A manifest exists only to go into a bundle.
    ensure_redistributable(recipe)
    files = _file_list(install_dir)
    cmake_packages = recipe.raw.get("package", {}).get("cmake_packages", [])
    pkg_config = recipe.raw.get("package", {}).get("pkg_config", [])
    abi = recipe.raw.get("abi", {})
    dep_list = runtime_dependencies(recipe, platform)
    if falls_back_to_build_deps(recipe.raw):
        names = ", ".join(d["name"] for d in dep_list) or "nothing on this platform"
        print(
            f"cvcpkg: warning: recipe '{recipe.name}' has depends.build but no "
            f"depends.runtime, so this bundle records its build deps as runtime "
            f"deps ({names}); declare depends.runtime ([] when it needs nothing "
            f"at run time) -- cvcpkg validate requires it",
            file=sys.stderr,
        )

    recipe_block = recipe.raw.get("recipe", {})
    description = recipe_block.get("description", "")
    built_at = datetime.now(timezone.utc).isoformat()
    is_host_tool = host_tool if host_tool is not None else bool(recipe.cross_toolchain_targets)
    manifest: dict[str, Any] = {
        "schema_version": 3,
        "bundle": {
            "name": recipe.name,
            "version": recipe.full_version,
            "upstream_version": recipe.upstream_version,
            "cvc_revision": recipe.cvc_revision,
            "platform": platform,
            "arch": arch,
            "build_type": config,
            "link": link,
            "abi": abi,
            **({"org": org_slug} if org_slug else {}),
            **({"host_tool": True} if is_host_tool else {}),
        },
        "contents": {
            "description": description,
            "files": files,
            "cmake_packages": cmake_packages,
            "pkg_config": pkg_config,
            # Carry the recipe's exclusivity slots into the bundle so an
            # installed prefix knows what it fills without needing the recipe.
            **({"provides": list(recipe.provides)} if recipe.provides else {}),
        },
        "dependencies": {
            "required": dep_list,
        },
        # Top-level virtual-package metadata (siblings of ``bundle:``): the
        # names this bundle satisfies and the host capabilities it requires.
        # Mirrors what BundleManifest.from_dict reads back, and is copied
        # verbatim into each catalog/index entry for capability-ranked
        # resolution.  ``contents.provides`` above is retained for the
        # installed-prefix view.
        **({"provides": list(recipe.provides)} if recipe.provides else {}),
        **(
            {"requires_capabilities": list(recipe.requires_capabilities)}
            if recipe.requires_capabilities
            else {}
        ),
        # The recipe's ``conflicts:``, so the catalog (via publish) and the
        # installed prefix both know what may not share a prefix with this
        # bundle without needing the recipe.
        **({"conflicts": list(recipe.conflicts)} if recipe.conflicts else {}),
        "integrity": {
            "sha256": "",
            "size_bytes": 0,
            "built_at": built_at,
        },
        "meta": {
            "recipe_sha256": (
                chain_hash(recipe, all_recipes, platform)
                if all_recipes
                else _sha256_file(recipe.recipe_dir / "recipe.yaml")
            ),
            "built_at": built_at,
            "maintainer": maintainer or recipe_block.get("maintainer", "Community"),
            "maintainer_email": recipe_block.get("maintainer_email", ""),
            "description": description,
            "homepage": recipe_block.get("homepage", ""),
            "license": recipe_block.get("license", ""),
            "tags": ",".join(recipe.tags) if recipe.tags else "",
            **({"kind": recipe.kind} if recipe.kind else {}),
        },
        "provenance": {
            "builder_hostname": _platform_module.node(),
            "builder_os": _platform_module.system(),
            "builder_os_version": _platform_module.version(),
            "builder_arch": _platform_module.machine(),
            "python_version": _platform_module.python_version(),
        },
    }
    return manifest


# ── Staging & archiving ─────────────────────────────────────────


# pathlib's glob metacharacters: an entry without them names one literal path.
_GLOB_MAGIC = re.compile(r"[*?[]")

# Extensions that only ever exist on one platform. An entry naming one of
# these is not REQUIRED to match when packing for a different platform -- see
# check_declared_files. Measured against the catalog: 84 declared entries in
# multi-platform recipes carry a platform-locked extension (e.g. ffmpeg's
# bin/avcodec-*.dll in a matrix that also builds linux), so without this the
# check would fire on recipes that are perfectly correct.
_PLATFORM_ONLY_SUFFIXES: dict[str, tuple[str, ...]] = {
    ".dll": ("windows",),
    ".lib": ("windows",),
    ".exe": ("windows",),
    ".pdb": ("windows",),
    ".dylib": ("macos",),
}
# Extensions that exist everywhere EXCEPT the listed platforms.
_PLATFORM_EXCLUDED_SUFFIXES: dict[str, tuple[str, ...]] = {
    ".so": ("windows",),
    ".a": ("windows",),
}


def _pkg_glob(entry: str | Mapping[str, Any]) -> str:
    """The glob pattern of a package.files entry (string or {glob, platforms})."""
    return entry["glob"] if isinstance(entry, Mapping) else entry


def _pkg_platforms(entry: str | Mapping[str, Any]) -> set[str] | None:
    """Explicit platform scope of a package.files entry, or None if unscoped."""
    if isinstance(entry, Mapping):
        plats = entry.get("platforms")
        if plats:
            return set(plats)
    return None


def _entry_applies_to(entry: str | Mapping[str, Any], platform: str) -> bool:
    """Is *entry* expected to match anything when packing for *platform*?"""
    # An explicit {glob, platforms} scope is authoritative -- it overrides the
    # suffix heuristic below, which only exists to guess for bare-string entries.
    scoped = _pkg_platforms(entry)
    if scoped is not None:
        return platform_in(platform, scoped)
    glob = _pkg_glob(entry)
    for suffix, only in _PLATFORM_ONLY_SUFFIXES.items():
        if suffix in glob:
            return platform_in(platform, only)
    for suffix, excluded in _PLATFORM_EXCLUDED_SUFFIXES.items():
        # ".so" also catches ".so.6"; guard against matching e.g. "foo.sox".
        if suffix in glob and platform_in(platform, excluded):
            return False
    return True


def _alternate_group(entry: str) -> str:
    """Key grouping the Unix/MSVC spelling pair of one library.

    ``add_library(foo STATIC)`` installs ``lib/libfoo.a`` on Unix but
    ``lib/foo.lib`` on MSVC, so recipes routinely declare BOTH ``lib/libfoo*``
    and ``lib/foo*`` -- 44 recipes in the catalog do. Exactly one of the pair
    matches on any given platform, so they must be judged together or the
    check fires on every correct build.
    """
    head, _, tail = entry.rpartition("/")
    stem = tail[3:] if tail.startswith("lib") else tail
    return f"{head}/{stem}"


def check_declared_files(
    install_dir: Path,
    package_files: Sequence[str | Mapping[str, Any]],
    platform: str,
) -> list[str]:
    """Return the ``package.files`` entries that match nothing in *install_dir*.

    ``package.files`` does not select what gets archived -- stage_bundle copies
    the whole install tree -- so it is a DECLARATION of what the bundle ships.
    Nothing used to verify it, and an entry that matched nothing was simply
    ignored. libcvc shipped twice that way: the recipe declared
    ``lib/libxmlrpc*`` and exported ``cvc::xmlrpc`` while the build had
    ``CVC_USING_XMLRPC`` off, so the bundle carried include/xmlrpc/ headers for
    a library it did not contain, and packing said nothing.

    Entries are judged in groups (see :func:`_alternate_group`) and skipped
    when they cannot apply to *platform* (see :func:`_entry_applies_to`), so a
    correct recipe does not trip this.
    """
    groups: dict[str, list[str]] = {}
    for entry in package_files:
        if not entry or not _entry_applies_to(entry, platform):
            continue
        glob = _pkg_glob(entry)
        groups.setdefault(_alternate_group(glob), []).append(glob)

    unmatched: list[str] = []
    for _key, entries in sorted(groups.items()):
        satisfied = False
        for entry in entries:
            if entry.endswith("/"):
                # Directory entries carry wildcards too ("include/ImageMagick*/",
                # "lib/cmake/fftw3*/"), so they must be globbed, not resolved
                # literally. A declared directory that exists but is EMPTY ships
                # nothing, so it does not satisfy the declaration either.
                stem = entry.rstrip("/")
                try:
                    candidates = install_dir.glob(stem)
                except (NotImplementedError, ValueError):
                    satisfied = True
                    break
                if any(c.is_dir() and next(c.iterdir(), None) is not None for c in candidates):
                    satisfied = True
                    break
                continue
            try:
                if next(install_dir.glob(entry), None) is not None:
                    satisfied = True
                    break
            except (NotImplementedError, ValueError):
                # A pattern pathlib cannot compile is a recipe bug, but it is
                # not evidence of a missing artifact -- do not fail the build.
                satisfied = True
                break
            # A symlink whose target ships in another package still ships: the
            # python3 meta-recipe's bin/python3 -> python3.13 points into
            # python313.  Before Python 3.12, pathlib's glob tests a literal
            # path component with exists(), which follows the link, so on the
            # BSD builders (Python 3.11) that dangling link matched nothing and
            # python3 failed to pack.  Wildcard components list the directory
            # and already see it; only a literal entry needs lexists().
            if not _GLOB_MAGIC.search(entry) and os.path.lexists(install_dir / entry):
                satisfied = True
                break
        if not satisfied:
            unmatched.extend(entries)
    return unmatched


def enforce_declared_files(
    install_dir: Path,
    package_files: Sequence[str | Mapping[str, Any]],
    platform: str,
    recipe_name: str,
    *,
    strict: bool = True,
) -> None:
    """Fail (or warn) when a recipe declares files the build did not produce."""
    # Env override so a fleet that trips this can be unblocked without a code
    # change or a recipe edit -- the flag alone would mean editing every caller.
    if strict and os.environ.get("CVCPKG_STRICT_GLOBS", "1") == "0":
        strict = False
    unmatched = check_declared_files(install_dir, package_files, platform)
    if not unmatched:
        return
    listed = "\n  ".join(unmatched)
    if not strict:
        print(
            f"cvcpkg: WARNING -- {recipe_name} declares package.files entries that "
            f"match nothing in the staged tree:\n  {listed}"
        )
        return
    raise BuildError(
        f"{recipe_name}: package.files declares {len(unmatched)} entr"
        f"{'y' if len(unmatched) == 1 else 'ies'} that match nothing in the "
        f"staged tree:\n  {listed}\n"
        "The bundle would ship without them. Either the build did not produce "
        "them (the usual cause -- a CMake option left at its default), or the "
        "recipe over-declares.\n"
        "Set CVCPKG_STRICT_GLOBS=0, or pass --no-strict-globs, to downgrade "
        "this to a warning."
    )


def enforce_wasm_exceptions(install_dir: Path, platform: str, recipe_name: str) -> None:
    """Refuse to pack a wasm or wasm-mt bundle with JS exceptions or JS longjmp in it.

    Every wasm package is built with ``-fwasm-exceptions`` (``EMCC_CFLAGS`` in
    ``_common/env-wasm.sh``). An object built with Emscripten's JS exception
    handling or JS longjmp can't link into a program built like that, and the
    reverse fails too. So one stale package breaks every consumer's link (see
    :mod:`cvcpkg.wasm_eh`).
    """
    if platform not in ("wasm", "wasm-mt"):
        return
    from cvcpkg.wasm_eh import check_wasm_exceptions

    problems, notes = check_wasm_exceptions(install_dir)
    for note in notes:
        print(f"cvcpkg: wasm exceptions -- {note}")
    if not problems:
        return
    listed = "\n  ".join(problems)
    raise BuildError(
        f"{recipe_name}: this {platform} bundle has objects built with Emscripten's JS "
        f"exception handling or JS setjmp/longjmp:\n  {listed}\n"
        "cvcpkg builds every wasm package with -fwasm-exceptions, and these objects can't "
        "link with ones built that way. env-wasm.sh passes the flag through EMCC_CFLAGS, so "
        "look for a build step that clears EMCC_CFLAGS, or one that passes "
        "-sSUPPORT_LONGJMP=emscripten or -sDISABLE_EXCEPTION_CATCHING=0."
    )


def check_noarch_wheels(install_dir: Path) -> list[str]:
    """The wheels installed under *install_dir* that are not ``*-none-any``.

    Each entry is ``<the .dist-info dir>: <its non-none-any tags>``.  pip
    records the tag of the wheel it installed in ``*.dist-info/WHEEL``, so this
    tells a compiled extension apart from a pure package without guessing from
    file types (setuptools and pip ship Windows .exe launchers in pure wheels).
    """
    bad: list[str] = []
    for wheel_file in sorted(install_dir.glob("**/*.dist-info/WHEEL")):
        try:
            text = wheel_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        tags = [ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith("Tag:")]
        off = [t for t in tags if not t.endswith("-none-any")]
        if off:
            bad.append(f"{wheel_file.parent.relative_to(install_dir).as_posix()}: {', '.join(off)}")
    return bad


def enforce_noarch_wheels(install_dir: Path, platform: str, recipe_name: str) -> None:
    """Refuse to pack an any/noarch bundle that holds a platform wheel.

    A generated python column is noarch when PyPI has a py3-none-any wheel, but
    it builds from the sdist, and some sdists compile an optional C extension
    whenever a compiler is there.  The noarch job then ships whichever host
    claimed it: pyrsistent-cp312 0.20.0+cvc.2 went out as any/noarch with a
    cp312-cp312-macosx_13_0_arm64 wheel inside (pvectorc.cpython-312-darwin.so),
    and cython-cp311 the same way before it (#53).
    """
    if platform != "any":
        return
    bad = check_noarch_wheels(install_dir)
    if not bad:
        return
    listed = "\n  ".join(bad)
    raise BuildError(
        f"{recipe_name}: this any/noarch bundle holds a platform-specific wheel:\n  {listed}\n"
        "Its sdist compiled an extension on this host, so the bundle would only work "
        "on hosts like this one.  If the extension is optional, turn it off for the "
        "build (tools/gen_python_recipes.py _PURE_BUILD_ENV); otherwise build the "
        "column per platform (_PREFER_BINARY)."
    )


def stage_bundle(
    install_dir: Path,
    manifest: dict[str, Any],
    staging_dir: Path,
    recipe_dir: Path | None = None,
    temp_prefixes: Sequence[Path | str] = (),
    linkage_allow: Sequence[str] = (),
    dep_prefixes: Sequence[Path | None] = (),
    scratch_dirs: Sequence[Path | str | None] = (),
    baked_path_allow: Mapping[str, str] | None = None,
    check_build_dirs: bool = True,
) -> None:
    """Copy the installed tree, manifest, and recipe into a staging directory.

    *temp_prefixes* names the build-time prefixes (deps / build-tool /
    install dirs) that will not exist wherever the bundle is unpacked;
    console-script shebangs pointing into them are rewritten to relocatable
    form — ``/usr/bin/env`` for POSIX text scripts (:func:`_rewrite_shebangs`),
    ``<launcher_dir>`` for the shebang embedded in Windows Scripts/*.exe
    launchers (:func:`_rewrite_exe_launchers`).  The rewrites run on the
    STAGED copy only: ``pack --from-prefix`` packages a tree the caller
    owns, which must come out of packing byte-identical.

    Raises :class:`PackError` when a staged ELF/Mach-O object still loads
    from, or searches, a path into the build machine — see
    :func:`check_relocatable`.  *linkage_allow* is the recipe's
    ``package.linkage_allow``; *dep_prefixes* hold the dependencies the bundle
    was built against, and the libraries of those the manifest's
    ``dependencies.required`` installs beside it must be reachable too.

    Raises :class:`PackError` too when a staged file has one of the build's
    directories compiled in as a string -- *temp_prefixes*, *install_dir* and
    *scratch_dirs* (the work dir, TMPDIR) -- or any cvcpkg scratch dir
    (:func:`check_baked_paths`; *baked_path_allow* is the recipe's
    ``package.baked_path_allow``).  ``pack --from-prefix`` passes
    *check_build_dirs* False: its prefix is the caller's own, so only cvcpkg's
    scratch-dir names are looked for.
    """
    # Copy entire install tree (preserve symlinks for toolchains like cosmocc)
    if install_dir.is_dir():
        shutil.copytree(install_dir, staging_dir, symlinks=True, dirs_exist_ok=True)

    _rewrite_shebangs(staging_dir, temp_prefixes)
    _rewrite_exe_launchers(staging_dir, temp_prefixes)
    runtime_deps: list[str] | None = None
    if "dependencies" in manifest:
        runtime_deps = _required_names((manifest["dependencies"] or {}).get("required") or [])
    check_relocatable(
        staging_dir,
        manifest["bundle"],
        temp_prefixes=(*temp_prefixes, install_dir),
        allow=linkage_allow,
        dep_prefixes=dep_prefixes,
        runtime_deps=runtime_deps,
    )
    check_no_homebrew(staging_dir, manifest["bundle"], allow=linkage_allow)
    check_baked_paths(
        staging_dir,
        manifest["bundle"],
        install_dirs=(*temp_prefixes, install_dir) if check_build_dirs else (),
        scratch_dirs=scratch_dirs if check_build_dirs else (),
        allow=baked_path_allow,
    )

    # Write the manifest under a subdirectory named for the bundle itself.
    # Every bundle installs into the same shared prefix, and extraction is a
    # blind merge -- a flat share/libcvc-deps/manifest.yaml would be
    # overwritten by whichever bundle extracted last, leaving every other
    # co-installed package's manifest clobbered and unverifiable.
    meta_dir = staging_dir / "share" / "libcvc-deps" / manifest["bundle"]["name"]
    meta_dir.mkdir(parents=True, exist_ok=True)
    with open(meta_dir / "manifest.yaml", "w") as f:
        yaml.dump(manifest, f, default_flow_style=False, sort_keys=False)

    # Include the recipe that produced this package
    if recipe_dir and recipe_dir.is_dir():
        dest_recipe = meta_dir / "recipe"
        dest_recipe.mkdir(parents=True, exist_ok=True)
        exts = {".yaml", ".sh", ".ps1", ".cmake", ".patch"}
        for f in sorted(recipe_dir.iterdir()):
            if f.is_file() and f.suffix in exts:
                shutil.copy2(f, dest_recipe / f.name)


# Homebrew's prefixes.  Nothing cvcpkg ships may point into them: a consumer
# machine has no Homebrew (and macOS CI moves it aside before building, #182).
HOMEBREW_PREFIXES = (
    "/opt/homebrew/",
    "/usr/local/opt/",
    "/usr/local/Cellar/",
    "/usr/local/Homebrew/",
    "/home/linuxbrew/",
)


def _exported_metadata(root: Path) -> Iterator[tuple[Path, str]]:
    """The staged files that hand compile/link flags or paths to consumers.

    pkg-config files, libtool archives, bin/*-config scripts, exported CMake
    package configs and CPython's build configuration.  Deliberately not every
    text file: CMake's own find modules and pkgconf's default search path
    legitimately *name* /opt/homebrew as a place to look.
    """
    for f in sorted(_prefix_files(root)):
        if f.is_symlink() or not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        name = f.name
        if (
            name.endswith((".pc", ".la"))
            or (rel.startswith("bin/") and name.endswith("-config"))
            or (
                rel.startswith("lib/")
                and "/cmake/" in f"/{rel}"
                and name.endswith(".cmake")
                and re.search(r"(?i)(config|targets)", name)
            )
            or (name.startswith("_sysconfigdata") and name.endswith(".py"))
            or (name == "Makefile" and "/config-" in rel)
        ):
            yield f, rel


def check_no_homebrew(root: Path, bundle: Mapping[str, Any], *, allow: Sequence[str] = ()) -> None:
    """Fail packing when exported build metadata points into Homebrew.

    check_relocatable already refuses a Mach-O that LOADS from Homebrew; this
    covers the text that propagates flags to consumers (a .pc's -I/-L, a
    -config script, python's _sysconfigdata CFLAGS/LDFLAGS), which no loader
    check sees.  A path under a *allow* prefix (``package.linkage_allow``) is
    vouched for and skipped.
    """
    allowed = tuple(a for a in allow if a)
    hits: list[str] = []
    for f, rel in _exported_metadata(root):
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            m = re.search("(" + "|".join(re.escape(x) for x in HOMEBREW_PREFIXES) + r")\S*", line)
            if m and not (allowed and m.group(0).startswith(allowed)):
                hits.append(f"  {rel}: {line.strip()[:160]}")
                break
    if hits:
        raise PackError(
            f"{bundle.get('name', '?')} ({bundle.get('platform', '?')}/{bundle.get('arch', '?')}): "
            f"{len(hits)} exported file(s) point into Homebrew, which no consumer has:\n"
            + "\n".join(hits[:40])
            + "\nBuild against cvcpkg dependencies only (macOS CI moves Homebrew aside); "
            "a deliberate fixed location goes in package.linkage_allow."
        )


def check_relocatable(
    root: Path,
    bundle: Mapping[str, Any],
    *,
    temp_prefixes: Sequence[Path | str] = (),
    allow: Sequence[str] = (),
    dep_prefixes: Sequence[Path | None] = (),
    runtime_deps: Sequence[str] | None = None,
) -> None:
    """Fail packing when a binary in *root* points into the build machine.

    The pack-time gate for relocatability, the check that was missing while
    cmake shipped ``RUNPATH /tmp/cvcpkg-builder/cvcpkg-job-cmake-.../lib``
    (linux, +cvc.1 to +cvc.6) and ``LC_RPATH /Users/runner/work/.../prefix/lib``
    (macos +cvc.5): those programs start on the builder and nowhere else.
    Every ELF/Mach-O object's RUNPATH/RPATH, NEEDED, LC_RPATH, LC_*_DYLIB and
    LC_ID_DYLIB is read (:func:`cvcpkg.linkage.audit_tree`); a path into
    *temp_prefixes*, a cvcpkg build directory, /tmp or a CI workspace fails
    the pack, as does — on macOS — any absolute path outside the OS
    (Homebrew, MacPorts).  On linux, a NEEDED library the bundle or one of its
    runtime dependencies ships must also be reachable through the object's own
    ``$ORIGIN`` RUNPATH, or the host's copy is loaded instead.  Those
    dependencies are *runtime_deps* and everything they require, as installed
    in *dep_prefixes* (:func:`_runtime_dep_libraries`); ``None`` counts every
    library in *dep_prefixes*.

    With *dep_prefixes*, a library loaded by name that neither the bundle nor
    that closure ships fails the pack too, on every platform: a Mach-O
    ``@rpath/`` load, or an ELF NEEDED that only some other package in
    *dep_prefixes* ships -- ffmpeg-lgpl 7.1.2+cvc.1 linked
    ``@rpath/libiconv.2.dylib`` from the shared pack-all prefix on macOS and
    never declared iconv (:func:`cvcpkg.linkage.undeclared_libs`).  Packing
    natively, the names in the OS's own library directories count as the OS's;
    on a BSD, an ELF NEEDED that only the host's ports or pkgsrc have
    (``/usr/local/lib``, ``/usr/pkg/lib``) fails the pack as well -- OpenBSD's
    ffmpeg-lgpl linked the ports ``libiconv.so.7.1``.
    An ELF RUNPATH/RPATH entry that is neither absolute nor ``$ORIGIN``-relative
    fails the pack on every platform, as does an empty one beside others
    (:func:`cvcpkg.linkage.elf_rpath_entry_problem`): the ``RIGIN`` that an
    autotools build's ``-Wl,-rpath,$ORIGIN`` becomes when make expands ``$O``
    shipped in libxext, libxshmfence and openssh, on NetBSD in every package,
    because no patchelf pass hides it there.
    A runtime dependency whose installed manifest lists no files may own any
    library in *dep_prefixes* that no other manifest lists, so those count as
    shipped for this check.  Runs on the staged tree, after the relocation
    pass (:func:`_make_relocatable`) has rewritten everything it can.
    """
    platform = str(bundle.get("platform", ""))
    prefixes = [p for p in dep_prefixes if p]
    dep_libs: dict[str, set[str]] | None = None
    prefix_libs: dict[str, set[str]] | None = None
    unlisted_libs: dict[str, set[str]] | None = None
    system_libs: frozenset[str] = frozenset()
    host_libs: dict[str, set[str]] | None = None
    listed: dict[str, list[str]] | None = None
    if platform not in _linkage.NO_LOADER_PATHS and prefixes:
        unlisted: list[str] = []
        dep_libs = _runtime_dep_libraries(prefixes, runtime_deps, unlisted)
        prefix_libs = _linkage.library_index(prefixes)
        if unlisted:
            listed = _listed_files(prefixes)
            unlisted_libs = _unlisted_libraries(prefix_libs, listed)
            print(
                f"cvcpkg: runtime dependencies {', '.join(sorted(unlisted))} list no installed "
                "files; a deps-prefix library no manifest lists counts as theirs"
            )
        if detect_platform() == platform:
            system_libs = _linkage.system_libraries(platform)
            if platform_family(platform) in _linkage.HOST_PACKAGE_ROOTS:
                # Absolute RUNPATH dirs too: ports' libperl is in perl5/.../CORE.
                rpaths = {e for _o, link in _linkage.iter_objects(root) for e in link.rpaths}
                host_libs = _linkage.host_package_libraries(platform, extra_dirs=rpaths)
    result = _linkage.audit_tree(
        root,
        platform,
        temp_prefixes,
        allow,
        dep_libs=dep_libs,
        prefix_libs=prefix_libs,
        unlisted_libs=unlisted_libs,
        system_libs=system_libs,
        host_libs=host_libs,
    )
    if result.ok:
        if result.objects:
            print(f"cvcpkg: relocatable OK — {result.objects} binary object(s) checked")
        return
    undeclared = ""
    if result.undeclared:
        owners = _library_owners(listed or _listed_files(prefixes), result.undeclared)
        shipped_by = "; ".join(f"{n} is {', '.join(owners[n])}'s" for n in sorted(owners))
        undeclared = (
            "\nA library that neither the bundle nor a runtime dependency ships was "
            "linked from whatever the build prefix held (a shared one holds unrelated "
            "packages): declare the package that ships it in depends.runtime, or keep "
            "the build from finding it. "
            + (f"In the build prefix, {shipped_by}. " if shipped_by else "")
        )
    if result.host_packages:
        undeclared += (
            "\nA library only the build host's packages have "
            f"({', '.join(sorted(result.host_packages))}) is missing wherever that "
            "package is not installed: build against cvcpkg's package and declare it, "
            "or without the feature that needs it. "
        )
    if undeclared:
        undeclared += (
            "A library the consumer must supply goes in package.linkage_allow, as "
            "reported (@rpath/libX.dylib, libX.so.N) or a prefix of it."
        )
    malformed = ""
    if any(f.malformed for f in result.findings):
        malformed = (
            "\nA malformed RUNPATH/RPATH entry is searched from the current directory, "
            "never from the object. `RIGIN` is a `$ORIGIN` that make expanded: the "
            "build's LDFLAGS held a bare `-Wl,-rpath,$ORIGIN`, which ./configure copied "
            "into the Makefiles. Put `$(cvc_make_origin_rpath)` in LDFLAGS instead "
            "(recipes/_common/rewrite-install-paths.sh) so they spell it `$$ORIGIN`. "
        )
    raise PackError(
        f"{bundle.get('name', '?')} ({platform}/{bundle.get('arch', '?')}): "
        f"{len(result.findings)} loader path(s) will not exist where the bundle is "
        "installed:\n"
        + _linkage.format_findings(result.findings)
        + "\nLink against the dependency through its installed prefix with a "
        "loader-relative RPATH ($ORIGIN/../lib, @loader_path/../lib) and declare it in "
        "depends.runtime; the relocation pass rewrites paths into this build's own "
        "prefixes and adds the $ORIGIN entries shipped libraries need, so anything "
        "left is either another build's directory or a library the build host "
        "provides (patchelf / install_name_tool missing also leaves them). See "
        "src/cvcpkg/linkage.py." + undeclared + malformed
    )


def check_baked_paths(
    root: Path,
    bundle: Mapping[str, Any],
    *,
    install_dirs: Sequence[Path | str | None] = (),
    scratch_dirs: Sequence[Path | str | None] = (),
    allow: Mapping[str, str] | None = None,
) -> None:
    """Fail packing when a staged file has a build directory compiled in.

    check_relocatable judges what the loader follows; this is every other path
    a program opens.  openssh 10.4.1+cvc.1 was configured with
    ``--sysconfdir=$CVC_INSTALL_DIR/etc/ssh``, so ssh read its config from, and
    sshd ran ``libexec/sshd-session`` out of, the job's
    ``/tmp/cvcpkg-builder/.../install``, which any local user can create.
    *install_dirs* are the install dir and the deps / build-tool / host-tool
    prefixes, *scratch_dirs* the rest of the job (work dir, TMPDIR); cvcpkg's
    scratch-dir names are matched whatever the dirs
    (:mod:`cvcpkg.baked_paths`).  Debug info, symbol tables, compiled-in
    source file names and the files in :data:`cvcpkg.baked_paths.HARMLESS_FILES`
    are exempt; *allow* is the recipe's ``package.baked_path_allow``.
    """
    dirs = _baked_paths.BuildDirs.of(install_dirs, scratch_dirs)
    result = _baked_paths.audit_tree(root, dirs, allow)
    exempt = _baked_paths.summarize_exempt(result)
    if result.ok:
        print(
            f"cvcpkg: no build paths compiled in — {result.files} file(s) checked"
            + (f" (exempt: {exempt})" if exempt else "")
        )
        return
    files = len({h.rel for h in result.hits})
    libtool = ""
    if any(h.rel.endswith(".la") for h in result.hits):
        libtool = (
            "\nA libtool archive (.la) names its libdir and its dependencies' -L dirs; "
            "a consumer's libtool link would search them and record them as RPATH. "
            "Delete them in the build script, as most recipes do: "
            "find \"$CVC_INSTALL_DIR\" -name '*.la' -delete."
        )
    raise PackError(
        f"{bundle.get('name', '?')} ({bundle.get('platform', '?')}/{bundle.get('arch', '?')}): "
        f"{files} file(s) have this build's directories compiled in, which exist on no "
        "consumer machine; under /tmp any local user can create them and plant what "
        "the program reads or runs there:\n"
        + _baked_paths.format_hits(result.hits)
        + "\nConfigure the runtime paths for where the bundle is installed: a system "
        "directory for config and state (--sysconfdir=/etc, --localstatedir=/var), or "
        "a path the program finds relative to itself (see recipes/openssl's "
        "modules-dir-beside-libcrypto.patch). A file whose paths are only ever "
        "printed goes in package.baked_path_allow, with the reason. See "
        "src/cvcpkg/baked_paths.py." + libtool
    )


#: Read size when copying a staged file into an archive member.
_ARCHIVE_COPY_BUFSIZE = 1 << 20


def _write_deterministic_tar(staging_dir: Path, fileobj: BinaryIO) -> None:
    """Stream an uncompressed tar of *staging_dir* into *fileobj*, deterministically.

    Zeroes mtime/uid/gid/uname/gname on every member over a sorted rglob so the
    byte stream is reproducible across machines.  Shared by every tar-based
    writer; the compressor wrapped around it (gzip/xz/bz2) must itself embed no
    timestamp for the resulting archive SHA-256 to stay reproducible.

    *fileobj* is the compressor writing to the output file, so member data goes
    through in ``_ARCHIVE_COPY_BUFSIZE`` pieces and packing needs no more memory
    than the compressor's own state, whatever the bundle's size.  (Building the
    tar in a BytesIO first held the whole payload, then a second copy of it, and
    killed small builders packing multi-GB noarch models.)  The archive bytes do
    not change: zlib, liblzma and libbz2 emit the same stream however the input
    is split when nothing flushes in between, and tarfile writes the same blocks
    to any file object.
    """
    with tarfile.open(fileobj=fileobj, mode="w", copybufsize=_ARCHIVE_COPY_BUFSIZE) as tf:
        for entry in sorted(staging_dir.rglob("*")):
            arcname = str(entry.relative_to(staging_dir))
            info = tf.gettarinfo(str(entry), arcname=arcname)
            # Zero timestamps for reproducibility
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            if info.isreg():
                with open(entry, "rb") as fobj:
                    tf.addfile(info, fobj)
            else:
                tf.addfile(info)


def _archive_tar_gz(staging_dir: Path, output: Path) -> str:
    """Create a deterministic .tar.gz archive. Returns SHA-256."""
    import gzip

    # gzip with mtime=0 so the gzip header is reproducible across machines.
    # The header also names the output file (fileobj's name, minus .gz).
    with open(output, "wb") as f_out:
        with gzip.GzipFile(fileobj=f_out, mode="wb", mtime=0) as gz:
            _write_deterministic_tar(staging_dir, gz)
    return _sha256_file(output)


def _archive_tar_xz(staging_dir: Path, output: Path) -> str:
    """Create a deterministic .tar.xz archive. Returns SHA-256."""
    import lzma

    # xz embeds no per-stream timestamp, so compressing the deterministic tar
    # bytes is itself reproducible.  LZMAFile's defaults (FORMAT_XZ, CRC64,
    # preset 6) are lzma.compress()'s, which earlier releases used.
    with open(output, "wb") as f_out:
        with lzma.LZMAFile(f_out, mode="wb") as xz:
            _write_deterministic_tar(staging_dir, xz)
    return _sha256_file(output)


def _archive_tar_bz2(staging_dir: Path, output: Path) -> str:
    """Create a deterministic .tar.bz2 archive. Returns SHA-256."""
    import bz2

    # bz2 embeds no per-stream timestamp, so compressing the deterministic tar
    # bytes is itself reproducible.  BZ2File's default level (9) is
    # bz2.compress()'s, which earlier releases used.
    with open(output, "wb") as f_out:
        with bz2.BZ2File(f_out, mode="wb") as bz:
            _write_deterministic_tar(staging_dir, bz)
    return _sha256_file(output)


def _archive_zip(staging_dir: Path, output: Path) -> str:
    """Create a .zip archive. Returns SHA-256."""
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for entry in sorted(staging_dir.rglob("*")):
            if entry.is_file():
                arcname = str(entry.relative_to(staging_dir))
                # Zero timestamp for reproducibility
                info = zipfile.ZipInfo(arcname, date_time=(2000, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                # Stream the file in rather than writestr() it whole.  Setting
                # file_size first is what writestr() does too: ZipFile picks
                # zip64 from it, so the bytes match what writestr() wrote.
                info.file_size = entry.stat().st_size
                with open(entry, "rb") as src, zf.open(info, mode="w") as dst:
                    shutil.copyfileobj(src, dst, _ARCHIVE_COPY_BUFSIZE)
    return _sha256_file(output)


def resolve_archive_format(recipe_format: str | None, platform: str) -> str:
    """Recipe-declared format if any, else the per-platform default."""
    return recipe_format or default_archive_format(platform)


def create_archive(
    staging_dir: Path,
    output_dir: Path,
    name: str,
    version: str,
    platform: str,
    arch: str,
    config: str,
    link: str,
    fmt: str | None = None,
) -> tuple[Path, str, int]:
    """Archive the staging directory. Returns (path, sha256, size).

    *fmt* is the recipe's ``package.archive_format`` (one of tar.gz/tar.xz/
    tar.bz2/zip) or None to pick the per-platform default (zip on windows,
    tar.gz everywhere else).  The extension rides on the basename; consumers
    sniff magic bytes, so the choice only affects producer output.
    """
    fmt = resolve_archive_format(fmt, platform)
    stem = f"{name}-{version}-{platform}-{arch}-{config}-{link}"
    output_dir.mkdir(parents=True, exist_ok=True)

    archive_path = output_dir / f"{stem}{_ARCHIVE_EXT[fmt]}"
    writer = {
        "tar.gz": _archive_tar_gz,
        "tar.xz": _archive_tar_xz,
        "tar.bz2": _archive_tar_bz2,
        "zip": _archive_zip,
    }[fmt]
    sha = writer(staging_dir, archive_path)

    size = archive_path.stat().st_size
    return archive_path, sha, size


# ── High-level entry points ────────────────────────────────────


def _mkworkdir(prefix: str, root: Path | None = None) -> Path:
    """Create a temporary work directory.

    When *root* is given the directory is created under *root*
    (which is created if it doesn't exist).  Otherwise the system
    temp directory is used.
    """
    if root is not None:
        root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=prefix, dir=root))
    return Path(tempfile.mkdtemp(prefix=prefix))


def _incremental_root() -> Path:
    """Root directory for persisted incremental build trees.

    Used by ``cvcpkg build --incremental`` (see :func:`build_recipe`).  Honours
    ``CVCPKG_INCREMENTAL_DIR`` then ``XDG_CACHE_HOME``, defaulting to
    ``~/.cache/cvcpkg/incremental``.
    """
    env = os.environ.get("CVCPKG_INCREMENTAL_DIR")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / "cvcpkg" / "incremental"
    return Path.home() / ".cache" / "cvcpkg" / "incremental"


def _incremental_work_dir(
    name: str, platform: str, config: str, link: str, root: Path | None = None
) -> Path:
    """Stable, reusable work dir keyed by (name, platform, config, link).

    Re-running a build with the same key reuses the persisted build tree so
    CMake recompiles only changed translation units.  The key includes
    platform/config/link so a mismatched build (e.g. a debug build after a
    release one) never reuses the wrong tree — it gets its own directory.

    *root* is the parent directory (``--work-dir`` when set); it defaults to
    :func:`_incremental_root`.
    """
    base = root if root is not None else _incremental_root()
    return base / f"{name}-{platform}-{config}-{link}"


def _write_bytes_preserving_mode(path: Path, data: bytes) -> None:
    """Write *data* to *path* even when the file is read-only.

    Dependency payloads legitimately ship read-only files -- perl installs
    ``lib/<ver>/<arch>/Config.pm`` mode 444 -- and a bare ``write_bytes``
    raises EACCES there.  Because prefix rewriting runs over a whole
    installed dependency tree, one such file aborted the entire dep install
    and took the build with it.

    The original mode is restored afterwards, so rewriting a baked path
    never silently leaves a file more writable than its package intended.
    """
    try:
        path.write_bytes(data)
        return
    except PermissionError:
        pass

    original = path.stat().st_mode
    try:
        path.chmod(original | stat.S_IWUSR)
        path.write_bytes(data)
    finally:
        try:
            path.chmod(original)
        except OSError:
            # Restoring the mode is best-effort: losing it must not mask a
            # successful write, and must not turn one unwritable file into a
            # failed dependency install.
            pass


def _write_text_preserving_mode(path: Path, text: str) -> None:
    """UTF-8 text form of :func:`_write_bytes_preserving_mode`."""
    _write_bytes_preserving_mode(path, text.encode("utf-8"))


def _merge_tree(src: Path, dst: Path) -> None:
    """Recursively merge *src* into *dst*, robust to symlinks and collisions.

    ``shutil.copytree`` cannot merge an install tree into a shared prefix:
    ``symlinks=False`` FOLLOWS links and dies on a dangling one (e.g. ncurses'
    ``lib/libpanel`` on macOS); ``symlinks=True`` recreates links with
    ``os.symlink`` and dies when the link ALREADY exists in *dst* (e.g.
    python311's ``bin/2to3`` after python312 installed it first). Handle both:
    copy symlinks *as* symlinks, replacing any existing dst entry; overwrite
    regular files; recurse into real directories.
    """
    dst.mkdir(parents=True, exist_ok=True)
    for entry in src.iterdir():
        target = dst / entry.name
        if entry.is_symlink():
            if target.is_symlink() or target.exists():
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            os.symlink(os.readlink(entry), target)
        elif entry.is_dir():
            _merge_tree(entry, target)
        else:
            shutil.copy2(entry, target)


def _prefix_files(target_dir: Path) -> Iterator[Path]:
    """Every path under *target_dir* except its top-level ``src/``.

    ``src/<name>/`` holds source packages' staged upstream trees
    (docs/source-recipes.md): data a recipe builds from, which the prefix
    rewrites below must not alter (an upstream .pc file or script there is not
    an installed one), and which can be large.
    """
    for dirpath, dirs, names in os.walk(target_dir):
        if Path(dirpath) == Path(target_dir) and "src" in dirs:
            dirs.remove("src")
        for name in dirs + names:
            yield Path(dirpath) / name


def _rewrite_pc_prefixes(target_dir: Path) -> None:
    """Rewrite ``prefix=`` lines in pkg-config ``.pc`` files under *target_dir*.

    When recipes are built into isolated per-component directories and
    then merged into a shared prefix, the ``.pc`` files retain the old
    ``prefix=`` path pointing at the (now deleted) temp directory.
    This helper rewrites the ``prefix=`` line to point at *target_dir*
    so that subsequent recipes find valid paths via ``pkg-config``.

    A ``${pcfiledir}``-relative prefix is left alone: it already resolves
    wherever the file lands, and its ``../`` count is relative to the file's
    own directory, not to *target_dir*.  Published bundles carry that form
    (recipes/_common/rewrite-install-paths.sh), and so do .pc files that
    Python packages ship inside site-packages.  Pointing pybind11's
    ``.../site-packages/pybind11/share/pkgconfig/pybind11.pc`` at the prefix
    root sent its includedir to ``<prefix>/include``, so every scipy column
    failed on the fleet with ``pybind11/pybind11.h: No such file or
    directory`` (2026-10-22) while ``cvcpkg install`` prefixes built fine.
    numpy's ``numpy/_core/lib/pkgconfig/numpy.pc`` broke the same way.
    """
    target_str = str(target_dir)
    for pc_file in (f for f in _prefix_files(target_dir) if f.suffix == ".pc"):
        try:
            text = pc_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = text.splitlines(keepends=True)
        rewritten = False
        for i, line in enumerate(lines):
            if line.startswith("prefix="):
                old_val = line[len("prefix=") :].strip()
                if old_val != target_str and not old_val.startswith("${pcfiledir}"):
                    lines[i] = f"prefix={target_str}\n"
                    rewritten = True
                break  # only the first prefix= line matters
        if rewritten:
            _write_text_preserving_mode(pc_file, "".join(lines))


# Regex matching a cvcpkg per-component temp install directory, e.g.
#   /tmp/cvcpkg-automake-ab12cd34/install
#   /var/folders/xx/.../cvcpkg-openssl-7f8g9h0i/install
#   /home/joe/cvcpkg-builder/cvcpkg-prefix-zstd-tl1ob1i9
#   C:/Users/joe/cvcpkg-builder/cvcpkg-job-glib-6g8q6v_y/cvcpkg-glib-hm_lc9i4/install
#   C:\Users\joe\AppData\Local\Temp\cvcpkg-glib-hm_lc9i4\install
# The key pattern is a directory component starting with "cvcpkg-".
#
# A Windows path's drive letter is part of the match.  Without it (the
# character class stops at ':', for PATH-style lists) the match began at
# "/Users/...", the "C:" before it survived, and the rewrite produced
# "C:C:\Users\...": glib's bin/gdbus-codegen carries its build-time datadir
# inside a Python string literal, and in a Windows builder job's deps prefix
# that line became
#   path = os.path.join('C:C:\Users\tfx\...\cvcpkg-prefix-gtk4-...\share', 'glib-2.0')
# which Python cannot even parse (truncated \UXXXXXXXX escape), so every
# gdbus-codegen run in gtk4's Windows build failed.  The lookbehind keeps a
# letter that ends a path component ("/opt/b:/tmp/cvcpkg-...") out of it.
_TEMP_PREFIX_RE = re.compile(
    r"(?:(?<![\w.\\/-])[A-Za-z]:)?"
    r"(?:[/\\][^\s'\",:;)}\]]+)?"
    r"[/\\]cvcpkg-[A-Za-z0-9_-]+-[A-Za-z0-9_]+[/\\]install"
)


# Data files that commonly bake the configure-time --prefix.  bin/ is scanned
# wholesale (interpreter scripts usually carry no extension), but elsewhere an
# extension allowlist keeps the reads bounded rather than slurping every byte of
# a multi-gigabyte prefix (llvm).  ``.pm`` matters because automake splits its
# baked libdir out into share/automake-X.Y/Automake/Config.pm, and ``.la`` because
# libtool archives carry an absolute ``libdir=``.
_BAKED_PATH_SUFFIXES = frozenset(
    {".pm", ".pl", ".la", ".pc", ".sh", ".m4", ".mk", ".am", ".in", ".cmake", ".py", ".conf"}
)

# Skip anything implausibly large for a script/data file; guards against reading
# a big binary that happens to match the allowlist.
_MAX_REWRITE_BYTES = 4 * 1024 * 1024


def _rewrite_script_prefixes(target_dir: Path) -> None:
    """Rewrite hardcoded temp-install paths in text files under *target_dir*.

    Autotools utilities (``aclocal``, ``automake``, ``libtoolize``, etc.)
    embed absolute ``--prefix`` paths at ``configure`` time.  When
    recipes are built into isolated temp directories and then merged to
    a shared prefix, these embedded paths become stale.

    Scans ``bin/`` plus files whose extension is in ``_BAKED_PATH_SUFFIXES``
    anywhere under *target_dir*, replacing cvcpkg temp install directories with
    *target_dir*.  Such a path always points at a deleted directory, so
    rewriting it is unambiguously correct.

    Looking beyond ``bin/`` matters: rewriting only ``bin/aclocal`` fixes
    aclocal but leaves ``automake`` broken, because its libdir lives in
    ``share/automake-X.Y/Automake/Config.pm`` and it reads ``$libdir/am/*.am``
    at runtime.

    The replacement takes the separators of the path it replaces: a path
    written with forward slashes gets *target_dir* with forward slashes.
    That is how nearly every generated file spells a Windows path (meson,
    CMake), and it is the only spelling that is safe inside a Python or CMake
    string, where a backslash starts an escape.  On POSIX both forms are the
    same string.
    """
    bin_dir = target_dir / "bin"
    target_str = str(target_dir)
    target_fwd = target_dir.as_posix()

    def _rehome(m: re.Match[str]) -> str:
        return target_str if "\\" in m.group(0) else target_fwd

    for path in _prefix_files(target_dir):
        if path.parent != bin_dir and path.suffix not in _BAKED_PATH_SUFFIXES:
            continue
        if not path.is_file():
            continue
        try:
            if path.stat().st_size > _MAX_REWRITE_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        # Never touch binaries: the replacement changes length, which would
        # corrupt offsets.  Check the whole file -- a NUL can sit past any
        # fixed-size sniff window.
        if b"\x00" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            # Decoding with errors="replace" and writing back would silently
            # replace undecodable bytes with U+FFFD, corrupting the file.
            continue
        # Replace via a function, not a string: re treats backslashes in a
        # replacement as escapes, so a Windows target_str (C:\Users\...) raises
        # "bad escape \U".  A callable's return value is used literally.
        new_text = _TEMP_PREFIX_RE.sub(_rehome, text)
        if new_text != text:
            _write_text_preserving_mode(path, new_text)


# A path component created by any of cvcpkg's mkdtemp calls: builder jobs
# (cvcpkg-job-<recipe>-<id>), their prefixes (cvcpkg-prefix-<recipe>-<id>),
# local pack work dirs (cvcpkg-<recipe>-<id>), and the builder work root
# itself (/tmp/cvcpkg-builder).  Unlike _TEMP_PREFIX_RE this deliberately
# does NOT require a trailing /install: a pip shebang bakes the *deps
# prefix* (.../cvcpkg-job-x-y/bin/python3.11), which that regex misses.
_TEMP_SHEBANG_RE = re.compile(r"/cvcpkg-[^/]+/")

# Script dirs scanned for shebangs.  A Windows console script is a
# Scripts/*.exe launcher whose interpreter path is embedded INSIDE the binary
# (pip/distlib append shebang + zip to a stub .exe); those get their own
# binary-aware pass, :func:`_rewrite_exe_launchers`, and the ``#!`` sniff below
# skips them (a PE starts ``MZ``).  But a package's ``scripts=`` files
# (jmespath's jp.py, xlsxwriter's vba_extract.py) land in Scripts/ as TEXT,
# with pip's ``#!C:\...\python.exe`` first line, so Scripts/ is scanned too.
_SHEBANG_DIRS = ("bin", "sbin", "libexec", "Scripts")

# pip's /bin/sh POLYGLOT wrapper, emitted instead of a plain ``#!`` whenever the
# interpreter path is too long for the kernel's shebang limit (~128 bytes on
# Linux) or contains a space::
#
#     #!/bin/sh
#     '''exec' /tmp/cvcpkg-builder/cvcpkg-job-<recipe>-<id>/.../bin/python3.11 "$0" "$@"
#     ' '''
#
# The interpreter is on line TWO, so the line-one rewrite below never saw it and
# passed the script through as a harmless ``#!/bin/sh``.
#
# Which form pip emits is decided by the TOTAL path length against the kernel's
# 128-byte BINPRM_BUF_SIZE, and that path is
# ``<work root>/cvcpkg-job-<name>-<id>/cvcpkg-prefix-<name>-<id>/bin/pythonX.Y``
# -- so it depends on the BUILDER as much as on the recipe.  The fleet's work
# roots differ by 15 characters (``/tmp/cvcpkg-builder/`` on star-*/rebota/lat
# vs ``/var/lib/cvcpkg-builder/cvcpkg-org/`` on prettyhatemachine), a window wide
# enough that one recipe emits the plain form on one host and the polyglot on
# another: torch-cp311 lands at 101 bytes on a /tmp builder, while
# torch-cp311-cuda -- five characters longer, and buildable ONLY on the CUDA
# host -- lands at 126 and goes polyglot.  Two corollaries: this is not a
# property of the recipe alone, and an audit over published artifacts
# UNDER-counts, because most packages were last built on a /tmp builder.
#
# Both readings survive substituting the interpreter token: sh parses ``'''exec'``
# as ``'' + 'exec'`` and execs the rest, while Python sees lines 2-3 as one
# triple-quoted string expression.
_SH_POLYGLOT_RE = re.compile(r"^('''exec' +)(\S+)( .*)$")


def _rewrite_sh_polyglot(
    path: Path,
    data: bytes,
    head_end: int,
    is_temp: Callable[[str], bool],
) -> bool:
    """Rewrite the interpreter inside pip's ``/bin/sh`` polyglot wrapper.

    *data* is the whole script, *head_end* the index of the first newline (end
    of the ``#!`` line).  Returns True when the file was rewritten.

    Only the interpreter TOKEN on line two is replaced, with the same
    ``/usr/bin/env <basename>`` form the plain-shebang path uses, so the sh
    reading (``exec /usr/bin/env python3.11 "$0" "$@"``) and the Python reading
    (lines 2-3 as one triple-quoted string) both keep working.
    """
    if head_end >= len(data):
        return False
    tail = data[head_end + 1 :]
    line2_end = tail.find(b"\n")
    if line2_end == -1:
        return False
    try:
        line2 = tail[:line2_end].decode("utf-8")
    except UnicodeDecodeError:
        return False
    m = _SH_POLYGLOT_RE.match(line2)
    if not m or not is_temp(m.group(2)):
        return False
    new_line2 = f"{m.group(1)}/usr/bin/env {m.group(2).rsplit('/', 1)[-1]}{m.group(3)}"
    _write_bytes_preserving_mode(
        path,
        data[: head_end + 1] + new_line2.encode() + tail[line2_end:],
    )
    return True


def _rewrite_shebangs(root: Path, temp_prefixes: Sequence[Path | str] = ()) -> None:
    """Rewrite build-prefix shebangs under *root*'s script dirs to env form.

    pip writes every console script (``bin/cython``, ``bin/pybind11-config``,
    ...) with a shebang naming the exact interpreter that ran the install —
    inside cvcpkg that is the job's ephemeral deps prefix::

        #!/tmp/cvcpkg-builder/cvcpkg-job-pybind11-cp311-abc123/bin/python3.11

    a path that exists on no consumer machine, so the staged script cannot
    execute from an installed prefix at all.  Recipes used to shim around it
    case-by-case (numpy fabricates a ``cython`` wrapper, contourpy sidesteps
    the dead ``pybind11-config`` via ``python -m pybind11 --pkgconfigdir``);
    rewriting here, on the staged tree, fixes every bundle in one place.

    The rewrite preserves the interpreter's basename and anchors it at env —
    ``#!/usr/bin/env python3.11`` — the same form the meson recipe has always
    used for its own wrapper.  The versioned name is shipped by the matching
    interpreter recipe, and the prefix ``bin/`` is on PATH both under an
    activated consumer prefix and inside a builder job (_build_env), so the
    script resolves its own column's interpreter in either context.

    A shebang is rewritten only when its interpreter clearly cannot survive
    packaging: it lives under one of *temp_prefixes* (the build's deps /
    build-tool / install prefixes) or under any ``cvcpkg-*`` directory
    component (every dir shape cvcpkg mkdtemps).  System interpreters
    (``#!/bin/sh``, ``#!/usr/bin/perl``) and already-relocatable env forms
    pass through untouched -- EXCEPT a ``#!/bin/sh`` that turns out to be
    pip's polyglot wrapper, whose real interpreter hides on line two
    (:func:`_rewrite_sh_polyglot`); that one is a build-prefix path like any
    other and is rewritten in place.  A matching shebang that carries interpreter
    *arguments* is left alone with a warning: Linux hands everything after
    the interpreter to it as ONE argument, so ``/usr/bin/env NAME ARG``
    would trade a broken path for a broken invocation.

    Windows text scripts get the same treatment.  pip writes them a
    ``#!C:\\...\\cvcpkg-prefix-x-y\\python.exe`` line, which the ``py``
    launcher runs, and a job dir like ``C:\\cvb\\...`` is one any local user
    can create on a consumer machine, so an unrewritten script ran whatever
    ``python.exe`` was planted there.  Such a path is matched as
    :func:`_rewrite_exe_launchers` matches it (either slash, any case), and
    becomes ``#!/usr/bin/env python``, which the launcher resolves on PATH.
    """
    prefixes = tuple(str(p).rstrip("/") for p in temp_prefixes if p)
    win_prefixes = tuple(_win_norm(p) for p in prefixes)

    def _is_temp(interp: str) -> bool:
        if any(interp.startswith(p + "/") for p in prefixes):
            return True
        if _TEMP_SHEBANG_RE.search(interp) is not None:
            return True
        if "\\" not in interp and interp[1:2] != ":":
            return False
        n = _win_norm(interp)
        if any(n.startswith(p + "/") for p in win_prefixes):
            return True
        return _TEMP_SHEBANG_RE.search(n) is not None

    count = 0
    for sub in _SHEBANG_DIRS:
        subdir = root / sub
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                if path.stat().st_size > _MAX_REWRITE_BYTES:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            if not data.startswith(b"#!"):
                continue
            newline_at = data.find(b"\n")
            head_end = newline_at if newline_at != -1 else len(data)
            try:
                line = data[2:head_end].decode("utf-8").strip()
            except UnicodeDecodeError:
                continue
            windows = line.startswith('"') or "\\" in line or line[1:2] == ":"
            if windows:
                # A Windows interpreter, possibly quoted, ends at ".exe".
                parsed = _parse_launcher_shebang(f"#!{line}\n".encode())
                if parsed is None:
                    continue
                interp, args = parsed
            else:
                fields = line.split(None, 1)
                if not fields:
                    continue
                interp, args = fields[0], fields[1] if len(fields) > 1 else ""
            if not _is_temp(interp):
                # Not a build-prefix interpreter on line one -- but pip may have
                # hidden one on line two behind a /bin/sh polyglot (see
                # _SH_POLYGLOT_RE).  Rewriting the token in place keeps both the
                # sh and the Python reading intact.
                rewritten = _rewrite_sh_polyglot(path, data, head_end, _is_temp)
                if rewritten:
                    count += 1
                continue
            if args:
                print(
                    f"cvcpkg: WARNING: {path.relative_to(root)}: build-prefix shebang"
                    f" carries interpreter arguments, left unrewritten: #!{line}"
                )
                continue
            name = re.split(r"[\\/]", interp)[-1]
            if name.casefold().endswith(".exe"):
                name = name[:-4]
            new_head = f"#!/usr/bin/env {name}".encode()
            # pip ends a Windows script's line with os.linesep; keep its CRLF.
            if windows and data[head_end - 1 : head_end] == b"\r":
                new_head += b"\r"
            rest = data[head_end:] if newline_at != -1 else b"\n"
            _write_bytes_preserving_mode(path, new_head + rest)
            count += 1
    if count:
        print(f"cvcpkg: rewrote {count} build-prefix shebang(s) to /usr/bin/env form")


# Script dirs scanned for Windows launcher .exes, and how far back from the
# appended archive the shebang line is searched for.  distlib reads the line
# into a MAX_PATH buffer, so a rewritten line must stay comfortably below
# 260 bytes -- ours is ~30.
_LAUNCHER_DIRS = ("Scripts", "bin")
_LAUNCHER_SHEBANG_WINDOW = 512
_LAUNCHER_MAX_SHEBANG = 250


def _win_norm(path_str: str) -> str:
    """Normalize a Windows-ish path for comparison: forward slashes, casefolded."""
    return path_str.replace("\\", "/").rstrip("/").casefold()


def _parse_launcher_shebang(seg: bytes) -> tuple[str, str] | None:
    """Split a launcher shebang segment into (interpreter, args).

    *seg* is the raw bytes between the stub PE image and the appended
    archive: ``#!<interpreter>[ args]\\r?\\n``.  The interpreter may be
    double-quoted (pip quotes paths containing spaces).  Returns None when
    the segment is not decodable as the UTF-8 line the stub itself expects.
    """
    if not seg.startswith(b"#!") or not seg.endswith(b"\n"):
        return None
    try:
        body = seg[2:].rstrip(b"\r\n").decode("utf-8").strip()
    except UnicodeDecodeError:
        return None
    if body.startswith('"'):
        closing = body.find('"', 1)
        if closing == -1:
            return None
        return body[1:closing], body[closing + 1 :].strip()
    # Unquoted: the stub delimits the interpreter at the last ``.exe``, not
    # at whitespace, so mirror that rather than splitting on spaces.
    lowered = body.casefold()
    end = lowered.rfind(".exe")
    while end != -1:
        after = body[end + 4 : end + 5]
        if after in ("", " ", "\t"):
            return body[: end + 4], body[end + 4 :].strip()
        end = lowered.rfind(".exe", 0, end)
    # No .exe anywhere: /usr/bin/env form, or something we don't understand.
    fields = body.split(None, 1)
    if not fields:
        return None
    return fields[0], fields[1] if len(fields) > 1 else ""


def _rewrite_exe_launchers(root: Path, temp_prefixes: Sequence[Path | str] = ()) -> None:
    """Rewrite build-prefix interpreter paths inside staged Scripts/*.exe.

    The Windows sibling of :func:`_rewrite_shebangs`.  pip builds each
    console script as a launcher .exe of three concatenated segments
    (distlib's ``ScriptMaker._write_script``)::

        <stub PE image> #!C:\\...\\cvcpkg-job-x-y\\python\\python.exe\\r\\n <zip of __main__.py>

    The embedded path names the interpreter that ran the install -- the
    job's ephemeral build prefix -- so on any consumer machine the launcher
    exits without running anything, same disease as the POSIX shebangs but
    with the path INSIDE the binary.

    The rewrite is a pure splice.  The stub locates the archive FROM THE END
    of the file (end-of-central-directory scan; distlib writes the zip with
    offsets relative to its own start) and then takes the line immediately
    preceding it as the shebang, so the segment between PE image and archive
    may change length freely as long as it stays newline-terminated and
    adjacent.  Python's zipimport recomputes the same way on the child side.

    The replacement anchors at the stub's own location::

        #!<launcher_dir>\\..\\python.exe

    ``<launcher_dir>\\`` is a literal prefix the stub resolves against its
    own directory (distlib's SUPPORT_RELATIVE_PATH, in every launcher since
    0.3.0; verified present in the stubs pip 25.0.1 and 26.2.1 embed, and
    exercised end-to-end under wine).  From ``<prefix>\\Scripts`` that
    reaches the interpreter at the merged prefix root, where the Windows
    python recipes stage python.exe (``PC\\layout``) -- mirroring the POSIX
    pass's reliance on the sibling ``bin/`` interpreter, but with no PATH
    contract at all: the stub's alternative ``/usr/bin/env NAME`` form
    hard-errors when NAME is not on PATH, and nothing guarantees a consumer
    prefix ROOT (not ``Scripts``) is.  The interpreter basename is
    preserved (python.exe vs pythonw.exe, versioned names).

    Only launchers whose interpreter clearly cannot survive packaging are
    touched, by the same rules as the POSIX pass but compared with Windows
    semantics (either slash, case-insensitive).  Already-relocatable forms
    (``<launcher_dir>``, ``/usr/bin/env``) pass through, which also makes
    the rewrite idempotent.  A matching launcher carrying interpreter
    arguments is left alone with a warning, mirroring the POSIX pass.
    """
    import io

    prefixes = tuple(_win_norm(str(p)) for p in temp_prefixes if p)

    def _is_temp(interp: str) -> bool:
        n = _win_norm(interp)
        if any(n.startswith(p + "/") for p in prefixes):
            return True
        return _TEMP_SHEBANG_RE.search(n) is not None

    count = 0
    for sub in _LAUNCHER_DIRS:
        subdir = root / sub
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.rglob("*.exe")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                if path.stat().st_size > _MAX_REWRITE_BYTES:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            if not data.startswith(b"MZ"):
                continue
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
                names = zf.namelist()
                # min() over header offsets, not the EOCD's central-directory
                # offset: zipfile has already folded the prepended-data delta
                # into header_offset, so this is the archive start in file
                # coordinates regardless of how the writer counted offsets.
                arc_start = min(zi.header_offset for zi in zf.infolist())
            except Exception:
                continue  # no appended archive: a real tool .exe, not a launcher
            if "__main__.py" not in names or not data.startswith(b"PK\x03\x04", arc_start):
                continue
            window_at = max(0, arc_start - _LAUNCHER_SHEBANG_WINDOW)
            sheb_rel = data.rfind(b"#!", window_at, arc_start)
            if sheb_rel == -1:
                continue
            seg = data[sheb_rel:arc_start]
            parsed = _parse_launcher_shebang(seg)
            if parsed is None:
                continue
            interp, args = parsed
            if interp.startswith("<launcher_dir>") or interp == "/usr/bin/env":
                continue
            if not _is_temp(interp):
                continue
            if args:
                print(
                    f"cvcpkg: WARNING: {path.relative_to(root)}: build-prefix launcher"
                    f" carries interpreter arguments, left unrewritten: #!{interp} {args}"
                )
                continue
            basename = interp.replace("\\", "/").rsplit("/", 1)[-1]
            if not basename:
                continue
            # Anchor at the launcher's own directory and climb to the staged
            # root, where the interpreter lives in the merged install prefix.
            depth = len(path.parent.relative_to(root).parts)
            new_interp = "<launcher_dir>\\" + "..\\" * depth + basename
            nl = b"\r\n" if seg.endswith(b"\r\n") else b"\n"
            new_seg = b"#!" + new_interp.encode() + nl
            if len(new_seg) > _LAUNCHER_MAX_SHEBANG:
                print(
                    f"cvcpkg: WARNING: {path.relative_to(root)}: rewritten launcher"
                    f" shebang would exceed the stub's line buffer, left unrewritten"
                )
                continue
            new_data = data[:sheb_rel] + new_seg + data[arc_start:]
            try:
                bad = zipfile.ZipFile(io.BytesIO(new_data)).testzip()
            except Exception:
                bad = "<unreadable>"
            if bad is not None:
                print(
                    f"cvcpkg: WARNING: {path.relative_to(root)}: launcher rewrite"
                    f" produced an unreadable archive ({bad}), left unrewritten"
                )
                continue
            _write_bytes_preserving_mode(path, new_data)
            count += 1
    if count:
        print(f"cvcpkg: rewrote {count} launcher exe(s) to <launcher_dir> form")


def build_recipe(
    recipe_dir: Path,
    *,
    platform: str = "",
    config: str = "release",
    link: str = "shared",
    prefix: Path | None = None,
    keep_build_dir: bool = False,
    host_platform: str = "",
    work_dir_root: Path | None = None,
    cross_toolchain_env: dict[str, str] | None = None,
    build_prefix: Path | None = None,
    host_tools_prefix: Path | None = None,
    incremental: bool = False,
    log_callback: Callable[[str], None] | None = None,
    tmp_dir: Path | None = None,
    host_prefix: Path | None = None,
) -> BuildContext:
    """Build a single recipe. Returns the BuildContext.

    *work_dir_root*, when given, is the parent directory in which the
    temporary work directory is created.  Otherwise the system temp
    directory (``$TMPDIR`` / ``/tmp``) is used.

    *tmp_dir*, when given, is the build's TMPDIR in place of
    ``<work dir>/tmp`` (:attr:`BuildContext.tmp_dir`).  The caller owns it and
    removes it.

    *incremental* keeps a STABLE work/build tree keyed by (recipe name,
    platform, config, link) under *work_dir_root* (or :func:`_incremental_root`
    when unset) and does NOT wipe the build dir afterwards, so a re-run
    recompiles only changed translation units.  An already-staged source tree
    is reused as-is (no re-fetch, no re-patch).  The default (non-incremental)
    path uses a fresh temp dir and cleans the build tree for a reproducible
    from-scratch build.

    *build_prefix* is the separate prefix holding the build-dependency
    closure (host tools, cross-toolchains, staged source packages) so the
    deliverable *prefix* ships only the runtime closure.  *host_tools_prefix*
    is a deprecated alias retained for callers written against the earlier
    host-tools-only separation.

    *host_prefix* is a cross build's host tools, resolved for the build machine
    (:attr:`BuildContext.host_prefix`); unlike *build_prefix* it never holds the
    target's closure.
    """
    if build_prefix is None:
        build_prefix = host_tools_prefix
    recipe = Recipe.load(recipe_dir)
    if not platform:
        platform = detect_platform()

    # Fail fast on a haiku job this builder cannot delegate.  run_build checks
    # again (it is the last line of defence, and other callers reach it
    # directly), but by then the source has been downloaded, extracted and
    # patched — minutes of work and a multi-gigabyte tree for a job whose
    # outcome was already decided by a missing CVCPKG_HAIKU_SSH.
    from cvcpkg import haikuhost as _haikuhost

    _haikuhost.ensure_delegatable(platform, host_platform)

    # wasm/wasi/cosmo only support static linking — shared libraries are
    # impossible in these environments.  Cosmopolitan produces one-file
    # Actually Portable Executables that statically link everything.
    if is_static_only_platform(platform):
        link = "static"

    if incremental:
        work_dir = _incremental_work_dir(recipe.name, platform, config, link, work_dir_root)
        work_dir.mkdir(parents=True, exist_ok=True)
    else:
        work_dir = _mkworkdir(f"cvcpkg-{recipe.name}-", work_dir_root)

    # Publish liveness into the scratch root so the fleet's disk reaper can
    # tell an in-flight build from a leaked one.  Without it the tree looks
    # abandoned within minutes -- the top directory's mtime stops advancing as
    # soon as build/ and install/ exist -- and a long build gets rm -rf'd out
    # from under itself.  See cvcpkg/heartbeat.py and
    # scripts/reap-stale-build-dirs.sh.
    with watched(work_dir, label=recipe.name):
        install_dir = work_dir / "install"
        build_dir = work_dir / "build"

        # Incremental re-runs reuse an already-staged source tree (recorded in a
        # marker) rather than re-fetching/re-extracting and re-patching — the latter
        # would fail (extract into an existing dir, patch an already-patched tree).
        # Vendored/local sources always build in place: fetch_source returns the
        # repo tree itself, never a copy, so this is a no-op re-fetch for them.
        source_marker = work_dir / ".cvcpkg-source"
        source_dir: Path | None = None
        if incremental and source_marker.is_file():
            staged = Path(source_marker.read_text(encoding="utf-8").strip())
            if staged.is_dir():
                source_dir = staged
        if source_dir is None:
            source_dir = fetch_source(
                recipe,
                work_dir,
                platform=platform,
                source_prefixes=(build_prefix, prefix, host_tools_prefix),
            )
            if recipe.patches:
                apply_patches(recipe, source_dir)
            if incremental:
                source_marker.write_text(str(source_dir), encoding="utf-8")

        ctx = BuildContext(
            recipe=recipe,
            platform=platform,
            config=config,
            link=link,
            prefix=prefix or install_dir,
            source_dir=source_dir,
            build_dir=build_dir,
            install_dir=install_dir,
            work_dir=work_dir,
            keep_build_dir=keep_build_dir,
            host_platform=host_platform,
            cross_toolchain_env=cross_toolchain_env or {},
            build_prefix=build_prefix,
            host_prefix=host_prefix,
            tmp_dir=tmp_dir,
        )

        run_build(ctx, log_callback=log_callback)
        # Before the tree is tested, mirrored into a prefix or packed, so the
        # texts reach every one of those.
        collect_licenses(recipe, source_dir, install_dir)

        if recipe.test_script:
            run_test(ctx, log_callback=log_callback)

        # Boot the artifact we just built and assert against it, if the recipe
        # asked for that.  Runs AFTER the host-side test and BEFORE staging, so a
        # guest that cannot boot never becomes a bundle.
        if recipe.vm_test:
            run_vm_test(ctx, log_callback=log_callback)

        # If the caller supplied an explicit --prefix that differs from the
        # per-recipe isolated install_dir, mirror install_dir into it so the
        # user's prefix actually gets populated. Without this, `cvcpkg build
        # --prefix X` and the source-fallback install path leave X empty.
        if prefix is not None and prefix != install_dir and install_dir.is_dir():
            prefix.mkdir(parents=True, exist_ok=True)
            # Preserve symlinks (don't follow them): install trees contain relative
            # version symlinks (libfoo.dylib -> libfoo.N.dylib) and occasionally a
            # dangling one; following them duplicates content and crashes on broken
            # links. Matches the staging copy above.
            _merge_tree(install_dir, prefix)

        if not keep_build_dir and not incremental:
            # Clean up build dir but keep install.  Incremental builds deliberately
            # keep it so the next run recompiles only what changed.
            if build_dir.is_dir():
                shutil.rmtree(build_dir, ignore_errors=True)

        return ctx


def pack_recipe(
    recipe_dir: Path,
    *,
    platform: str = "",
    arch: str = "",
    config: str = "release",
    link: str = "shared",
    prefix: Path | None = None,
    output_dir: Path | None = None,
    keep_build_dir: bool = False,
    maintainer: str = "",
    work_dir_root: Path | None = None,
    log_callback: Callable[[str], None] | None = None,
    host_platform: str = "",
    cross_toolchain_env: dict[str, str] | None = None,
    cvc_revision: int | None = None,
    strict_globs: bool = True,
    tmp_dir: Path | None = None,
    host_prefix: Path | None = None,
) -> tuple[Path, str, int]:
    """Build + package a recipe. Returns (archive_path, sha256, size).

    *cvc_revision*, when set, overrides the recipe's committed revision for
    this bundle's manifest and archive name (``cvcpkg pack --bump``).  The
    recipe on disk is not modified.

    *tmp_dir* is the build's TMPDIR, as for :func:`build_recipe`; so is
    *host_prefix*, a cross build's host tools.

    A platform-independent recipe (all matrix entries ``platform: any``) is
    always packaged as a single ``any``/``noarch`` bundle, regardless of the
    host it is built on and of the ``platform``/``arch`` the caller passes.  A
    build can't literally run "on any", so it still compiles/installs on a
    concrete host; only the resulting package's identity is noarch.  This is
    what lets ``builds submit-dag`` schedule such a recipe once and publish it
    once, rather than fanning out an arch-pinned bundle per host.
    """
    from cvcpkg.platform import detect_platform

    recipe = Recipe.load(recipe_dir)
    # Before the build: no point downloading a toolkit only to refuse it.
    ensure_redistributable(recipe)

    # The platform this bundle is being built FOR; empty means "this host".
    target_platform = platform or detect_platform()
    # The host we actually build on. "any" is not a real host, so fall back to
    # the detected platform for the compile/install step.
    build_platform = detect_platform() if target_platform == "any" else target_platform
    if not arch:
        # From the platform being built, not the host: a wasm bundle packed on an
        # x86_64 host is wasm32, as pack_from_prefix and install already have it.
        # detect_arch() here tagged it x86_64, so it never resolved for consumers.
        arch = _detect_arch_for_platform(build_platform)
    # The package identity follows the matrix entry that drives THIS build: a
    # target served by the `any` fallback publishes one noarch bundle shared by
    # every such target, a target with its own entry publishes under that name.
    is_any = _serves_target_via_any(recipe, target_platform, host_platform)
    pkg_platform = "any" if is_any else build_platform
    pkg_arch = "noarch" if is_any else arch
    # A noarch bundle is also config/link-neutral: published once as none/none
    # whatever variant the caller asked for, and always built as release/shared
    # so that one bundle comes from one deterministic build.  So is every other
    # bundle of a recipe with an `any` entry (a pure-Python column's windows one).
    if is_any or recipe.variant_neutral:
        config, link = NEUTRAL_BUILD_VARIANT
    elif NEUTRAL_CONFIG in (config, link):
        raise BuildError(
            f"{recipe.name}: config/link 'none' is only for platform-independent "
            f"bundles (a recipe with an `any` entry), and {recipe.name} has none"
        )

    if output_dir is None:
        output_dir = Path.cwd() / "dist"

    ctx = build_recipe(
        recipe_dir,
        platform=build_platform,
        config=config,
        link=link,
        prefix=prefix,
        keep_build_dir=keep_build_dir,
        work_dir_root=work_dir_root,
        log_callback=log_callback,
        host_platform=host_platform,
        cross_toolchain_env=cross_toolchain_env,
        tmp_dir=tmp_dir,
        host_prefix=host_prefix,
    )

    # Stamp the bundle at the caller-chosen revision (``--bump``).  Recipe is a
    # mutable dataclass, and full_version derives from cvc_revision, so this one
    # assignment flows into both the manifest and the archive filename below.
    if cvc_revision is not None:
        ctx.recipe.cvc_revision = cvc_revision

    # From what the build ran as, not what was asked: build_recipe forces
    # static on the static-only platforms (wasm/wasi/cosmo).
    pkg_config, pkg_link = variant_for(
        pkg_platform, pkg_arch, ctx.config, ctx.link, neutral=ctx.recipe.variant_neutral
    )

    # ── glibc floor gate (linux) ────────────────────────────────────────
    # glibc is backward- but not forward-compatible, so a bundle built on a
    # newer glibc than a consumer's simply refuses to start:
    #     version `GLIBC_2.38' not found (required by libpython3.13t.so.1.0)
    # On a heterogeneous fleet that is decided by WHICH BUILDER picked the job,
    # which makes it intermittent and very hard to attribute — it silently
    # broke the cp313t python column (built on the one 2.39 host, unusable on
    # the four 2.35 ones). Verify here, where the artifact and the cause are
    # both in hand, rather than at some consumer months later. This is the
    # auditwheel step of cvcpkg's manylinux analogue; the routing half lives in
    # submit-dag (jobs require a glibc<floor> builder capability).
    if pkg_platform == "linux":
        from cvcpkg import glibc as _glibc

        _ok, _req, _msg = _glibc.check_floor(ctx.install_dir)
        if not _ok:
            raise BuildError(f"{ctx.recipe.name}: glibc floor violation — {_msg}")
        if _req is not None:
            print(f"cvcpkg: glibc floor OK — {_msg}")
    # The same for FreeBSD, whose majors are separate columns (freebsd.py):
    # a freebsd15 bundle built on a 14.x builder, or the reverse, would be
    # filed under an ABI it does not have and fail on every consumer.  A
    # `prebuilt` recipe repackages upstream's binaries (rust's are linked
    # against an older FreeBSD on purpose), so their ABI baseline is upstream's
    # and the check is for what cvcpkg compiles.
    if platform_family(pkg_platform) == "freebsd" and ctx.recipe.source.type == "prebuilt":
        print(
            f"cvcpkg: FreeBSD column check skipped — {ctx.recipe.name} repackages upstream binaries"
        )
    elif platform_family(pkg_platform) == "freebsd":
        from cvcpkg import freebsd as _freebsd

        _ok, _msg = _freebsd.check_column(ctx.install_dir, pkg_platform)
        if not _ok:
            raise BuildError(f"{ctx.recipe.name}: FreeBSD column violation — {_msg}")
        print(f"cvcpkg: FreeBSD column OK — {_msg}")

    # ── kind: image layout gate ─────────────────────────────────────────
    # An image package's staged tree is merged into a SHARED prefix, so a file
    # left at the root of the install dir lands at the prefix root under a
    # generic name (metadata.yaml, README.md) and the second image package
    # clobbers the first.  Confine every image to share/<name>/ and require a
    # schema-valid image.yaml there, so `cvcpkg image` can find it and a shell
    # consumer can derive the disk path from the package name alone.  Checked
    # against the REAL staged tree here — package.files is only declarative.
    if ctx.recipe.kind == "image":
        from cvcpkg import images as _images

        _img_errors = _images.check_staged_image_tree(ctx.install_dir, ctx.recipe.name)
        if _img_errors:
            raise BuildError(
                f"{ctx.recipe.name}: kind 'image' layout violation:\n  " + "\n  ".join(_img_errors)
            )
        print(f"cvcpkg: image layout OK — share/{ctx.recipe.name}/ (image.yaml validated)")

    # package.files is a DECLARATION of what this bundle ships, and until now
    # nothing checked it against the tree that was actually built.
    enforce_declared_files(
        ctx.install_dir,
        ctx.recipe.package_files,
        pkg_platform,
        ctx.recipe.name,
        strict=strict_globs,
    )
    enforce_noarch_wheels(ctx.install_dir, pkg_platform, ctx.recipe.name)
    enforce_wasm_exceptions(ctx.install_dir, pkg_platform, ctx.recipe.name)

    manifest = generate_manifest(
        ctx.recipe,
        ctx.install_dir,
        pkg_platform,
        pkg_arch,
        pkg_config,
        pkg_link,
        maintainer=maintainer,
    )

    staging = ctx.work_dir / "staging"
    # parents/exist_ok: defensive against a work_dir that a /tmp reaper (or,
    # historically, a concurrent same-recipe job's over-broad cleanup) may
    # have disturbed — fail later in stage_bundle with a clearer cause than a
    # bare FileNotFoundError on mkdir.
    staging.mkdir(parents=True, exist_ok=True)
    stage_bundle(
        ctx.install_dir,
        manifest,
        staging,
        recipe_dir=ctx.recipe.recipe_dir,
        temp_prefixes=(ctx.prefix, ctx.build_prefix, ctx.host_prefix, ctx.install_dir),
        linkage_allow=ctx.recipe.linkage_allow,
        dep_prefixes=(ctx.prefix,),
        scratch_dirs=(ctx.work_dir, ctx.tmp_dir),
        baked_path_allow=ctx.recipe.baked_path_allow,
    )

    archive_path, sha256, size = create_archive(
        staging,
        output_dir,
        ctx.recipe.name,
        ctx.recipe.full_version,
        pkg_platform,
        pkg_arch,
        pkg_config,
        pkg_link,
        fmt=ctx.recipe.archive_format,  # None → per-platform default
    )

    print(f"cvcpkg: packed {archive_path.name} ({size:,} bytes)")
    print(f"cvcpkg: sha256: {sha256}")

    # Cleanup
    if not keep_build_dir and ctx.work_dir.is_dir():
        shutil.rmtree(ctx.work_dir, ignore_errors=True)

    return archive_path, sha256, size


def _other_bundle_manifests(prefix: Path, name: str) -> list[str]:
    """Packages other than *name* with a cvcpkg manifest installed in *prefix*.

    Looks where installed bundles keep theirs: ``share/libcvc-deps/<pkg>/manifest.yaml``,
    and the flat ``share/libcvc-deps/manifest.yaml`` of older bundles (named by its
    ``bundle.name``).  *name*'s own manifest, e.g. from re-packing an installed
    copy, is not counted.
    """
    meta = prefix / "share" / "libcvc-deps"
    if not meta.is_dir():
        return []
    others = [m.parent.name for m in sorted(meta.glob("*/manifest.yaml")) if m.parent.name != name]
    flat = meta / "manifest.yaml"
    if flat.is_file():
        try:
            owner = (yaml.safe_load(flat.read_text(encoding="utf-8")) or {})["bundle"]["name"]
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            owner = ""
        if owner != name:
            others.append(owner or "share/libcvc-deps/manifest.yaml")
    return others


def pack_from_prefix(
    recipe_dir: Path,
    prefix: Path,
    *,
    platform: str = "",
    arch: str = "",
    config: str = "release",
    link: str = "shared",
    version_override: str = "",
    output_dir: Path | None = None,
    maintainer: str = "",
    org_slug: str = "",
    cvc_revision: int | None = None,
    strict_globs: bool = True,
) -> tuple[Path, str, int]:
    """Package an already-installed prefix as if built by :func:`pack_recipe`.

    Downstream projects that build with their own toolchain (e.g. libcvc's
    CMake superbuild) can stage their install tree, then hand it to
    cvcpkg for archive layout, manifest generation, and sha256/size
    accounting — the same code path :func:`pack_recipe` and the server
    already trust. This avoids duplicating manifest schema knowledge in
    every downstream CI script.

    Args:
        recipe_dir: Directory containing ``recipe.yaml`` with the
            metadata (name, deps, cmake_packages, tags, …).
        prefix: Directory containing the already-installed tree
            (``prefix/bin``, ``prefix/lib``, ``prefix/include``, …).
        platform / arch: Auto-detected when empty. Downstream typically
            passes these explicitly to match the built binaries.
        config: Build config tag (``release`` / ``debug`` / …).
        link: ``shared`` or ``static``.
        version_override: If set, replaces ``recipe.upstream_version``
            in the emitted manifest and archive filename. Downstream
            projects that derive their version from git/CMake pass this
            so they don't need to edit the recipe on every release.
            The ``+cvc.<rev>`` suffix from the recipe is preserved.
        output_dir: Where to write the archive. Defaults to ``./dist``.
        maintainer: Overrides ``recipe.maintainer`` in the manifest.
        org_slug: Organisation slug recorded in the manifest.
        cvc_revision: If set, overrides the recipe's committed revision for
            this bundle (``cvcpkg pack --bump``).  Composes with
            ``version_override``: the upstream part is replaced and the
            revision is set independently.  The recipe on disk is untouched.

    Returns:
        ``(archive_path, sha256, size_bytes)`` — same shape as
        :func:`pack_recipe`.
    """
    if not prefix.is_dir():
        raise RecipeError(f"prefix directory does not exist: {prefix}")

    recipe = Recipe.load(recipe_dir)
    ensure_redistributable(recipe)

    # The whole prefix is staged, so another package's manifest in it would ship
    # in this bundle: installing it overwrites that package's record, and publish
    # cannot tell which manifest is the bundle's (it refuses such archives).
    others = _other_bundle_manifests(prefix, recipe.name)
    if others:
        raise PackError(
            f"{recipe.name}: --from-prefix {prefix} also holds the cvcpkg manifests of "
            f"{', '.join(others)}, so the bundle would carry those packages too. This is "
            "a prefix with dependencies installed in it, not this package's install "
            "tree: pack from a directory holding only what its build installed (or run "
            "`cvcpkg pack` without --from-prefix, which isolates the install itself)."
        )

    if version_override:
        # Preserve the recipe's ``+cvc.<rev>`` cvc_revision suffix so the
        # archive name and manifest stay consistent with the rest of the
        # ecosystem.
        recipe = replace(recipe, upstream_version=str(version_override))

    if cvc_revision is not None:
        recipe = replace(recipe, cvc_revision=cvc_revision)

    if not platform:
        platform = detect_platform()
    if not arch:
        # Derive the arch FROM THE TARGET PLATFORM, not the host. --from-prefix
        # skips the build, so there is no toolchain to infer arch from; a wasm-mt
        # prefix packed on an x86_64 host must still be tagged wasm32 (matching
        # _detect_arch_for_platform, which build_recipe uses). Using detect_arch()
        # here mis-tagged wasm/wasi/cosmo bundles with the host arch so they never
        # resolved for their real consumers.
        arch = _detect_arch_for_platform(platform)

    # wasm/wasi/cosmo never link shared; keep the invariant used by build_recipe.
    if is_static_only_platform(platform):
        link = "static"
    # An any/noarch bundle is config/link-neutral (none/none), as in pack_recipe,
    # and so is every bundle of a recipe with an `any` entry.
    config, link = variant_for(platform, arch, config, link, neutral=recipe.variant_neutral)

    if output_dir is None:
        output_dir = Path.cwd() / "dist"

    # Same declaration check as pack_recipe. This is the path libcvc's publish
    # workflow uses (`cvcpkg pack ... --from-prefix stage`), which is exactly
    # where the missing cvc::xmlrpc shipped.
    enforce_declared_files(
        prefix,
        recipe.package_files,
        platform,
        recipe.name,
        strict=strict_globs,
    )
    enforce_noarch_wheels(prefix, platform, recipe.name)
    enforce_wasm_exceptions(prefix, platform, recipe.name)

    manifest = generate_manifest(
        recipe,
        prefix,
        platform,
        arch,
        config,
        link,
        maintainer=maintainer,
        org_slug=org_slug,
    )

    # Licence texts go into the staged copy and the manifest, never the
    # caller's prefix (see _from_prefix_licenses).
    extra_licenses = _from_prefix_licenses(recipe, prefix)
    if extra_licenses:
        contents = manifest.setdefault("contents", {})
        contents["files"] = sorted(
            set(contents.get("files") or []) | {rel for _, rel in extra_licenses}
        )

    staging = Path(tempfile.mkdtemp(prefix=f"cvcpkg-pack-{recipe.name}-"))
    try:
        stage_bundle(
            prefix,
            manifest,
            staging,
            recipe_dir=recipe.recipe_dir,
            temp_prefixes=(prefix,),
            linkage_allow=recipe.linkage_allow,
            baked_path_allow=recipe.baked_path_allow,
            check_build_dirs=False,
        )
        for src_file, rel in extra_licenses:
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_file, target)
            os.chmod(target, 0o644)
        if extra_licenses:
            print(
                f"cvcpkg: licence texts: share/licenses/{recipe.name}/ "
                f"({', '.join(Path(rel).name for _, rel in extra_licenses)})"
            )
        archive_path, sha256, size = create_archive(
            staging,
            output_dir,
            recipe.name,
            recipe.full_version,
            platform,
            arch,
            config,
            link,
            fmt=recipe.archive_format,  # None → per-platform default
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    print(f"cvcpkg: packed {archive_path.name} ({size:,} bytes)")
    print(f"cvcpkg: sha256: {sha256}")

    return archive_path, sha256, size


# ── Recipe listing / inspection ─────────────────────────────────

# ── Dependency resolution ───────────────────────────────────────


def _dep_qualified_name(d: str | dict) -> str:
    """Return the qualified name for a dependency entry.

    Supports:
    - Plain string: ``"zlib"``
    - Org-qualified string: ``"myorg/custom-lib"``
    - Dict with optional ``org``: ``{"name": "lib", "org": "myorg"}``
    """
    if isinstance(d, str):
        return d  # already plain or "org/name"
    org = d.get("org", "")
    return qualified_name(d["name"], org)


def _dep_names(recipe: Recipe, platform: str = "") -> list[str]:
    """Extract all dependency names from a recipe for build ordering.

    If *platform* is given, dependencies with a ``platforms`` list that
    does not include *platform* are skipped.

    Collects entries from ``depends.build`` (build-only),
    ``depends.runtime`` (consumer-facing), and ``depends.host_tools``
    so that all prerequisites are built before this recipe.

    Names are returned in qualified form (``org/name``) when the
    dependency specifies an organization.
    """
    depends = recipe.raw.get("depends", {})
    build_deps = depends.get("build", [])
    runtime_deps = depends.get("runtime", [])
    host_tools = depends.get("host_tools", [])
    names: list[str] = []
    for d in build_deps + runtime_deps:
        if isinstance(d, str):
            names.append(d)
        elif isinstance(d, dict):
            plats = d.get("platforms")
            if plats and platform and not platform_in(platform, plats) and "any" not in plats:
                continue
            names.append(_dep_qualified_name(d))
    for t in host_tools:
        if isinstance(t, str):
            names.append(t)
        elif isinstance(t, dict):
            names.append(_dep_qualified_name(t))
    return names


def _dep_names_for_role(recipe: Recipe, role: str, platform: str = "") -> set[str]:
    """Dependency names of *recipe* for a single role.

    *role* is one of ``build``, ``runtime`` or ``host_tools``.  Platform-scoped
    entries (``platforms: [...]``) that exclude *platform* are skipped, matching
    :func:`_dep_names`.
    """
    return set(_dep_specs_for_role(recipe, role, platform))


def _dep_specs_for_role(recipe: Recipe, role: str, platform: str = "") -> dict[str, list[str]]:
    """Dependency names of *recipe* for a single role, with their version constraints.

    Maps each name :func:`_dep_names_for_role` returns to the ``version:``
    strings its entries carry (``"==4.0.14+cvc.2"``, ``"^3.0"``), in recipe
    order and without repeats; an unpinned dependency maps to ``[]``.
    """
    entries = recipe.raw.get("depends", {}).get(role, []) or []
    specs: dict[str, list[str]] = {}
    for d in entries:
        if isinstance(d, str):
            specs.setdefault(d, [])
        elif isinstance(d, dict):
            plats = d.get("platforms")
            if plats and platform and not platform_in(platform, plats) and "any" not in plats:
                continue
            have = specs.setdefault(_dep_qualified_name(d), [])
            spec = str(d.get("version") or "").strip()
            if spec and spec not in have:
                have.append(spec)
    return specs


def resolve_dep_closures(
    targets: list[str],
    all_recipes: dict[str, Recipe],
    platform: str = "",
) -> tuple[set[str], set[str]]:
    """Split the dependency graph of *targets* by placement role.

    Placement is decided by the dependency *edge*, not by what a package is --
    ``platform: any`` and "source" packages are not special.  Returns
    ``(runtime_closure, build_closure)``:

    - **runtime_closure** — reachable from a target through ``depends.runtime``
      edges only.  These ship, so they belong in the install prefix.
    - **build_closure** — reachable only by traversing at least one build edge
      (``depends.build`` / ``depends.host_tools``), plus everything those deps
      themselves need in order to function.  Build-time only, so they belong in
      the build prefix and are stripped on install unless kept.

    A package reachable both ways lands in the runtime closure (it ships
    regardless) and stays visible to the build.  *targets* appear in neither
    set: the caller builds them into the deliverable prefix.
    """

    def _runtime_of(name: str) -> set[str]:
        r = all_recipes.get(name)
        return _dep_names_for_role(r, "runtime", platform) if r else set()

    def _buildish_of(name: str) -> set[str]:
        r = all_recipes.get(name)
        if not r:
            return set()
        return _dep_names_for_role(r, "build", platform) | _dep_names_for_role(
            r, "host_tools", platform
        )

    # 1. Runtime closure: runtime edges only, from the targets.
    runtime_closure: set[str] = set()
    queue = [d for t in targets for d in _runtime_of(t)]
    while queue:
        n = queue.pop()
        if n in runtime_closure:
            continue
        runtime_closure.add(n)
        queue.extend(_runtime_of(n))

    # 2. Build seeds: build edges out of the targets and of anything that ships
    #    (a shipped package still has to be built).
    seeds: set[str] = set()
    for n in [*targets, *runtime_closure]:
        seeds |= _buildish_of(n)

    # 3. Build closure: everything reachable from a seed by any edge -- a build
    #    dep needs its own runtime deps present to run, and may need build deps
    #    of its own.
    build_closure: set[str] = set()
    queue = list(seeds)
    while queue:
        n = queue.pop()
        if n in build_closure:
            continue
        build_closure.add(n)
        queue.extend(_runtime_of(n) | _buildish_of(n))

    # Anything that ships wins: it is in the install prefix and still visible to
    # the build, so it must not be duplicated into the build prefix.
    build_closure -= runtime_closure
    build_closure -= set(targets)
    return runtime_closure, build_closure


def _discover_cross_toolchains(
    all_recipes: list[Recipe],
    target_platform: str,
    host_platform: str,
) -> list[Recipe]:
    """Find recipes that provide cross-compilation toolchains.

    Scans all recipes for ``cross_toolchain.target_platforms`` entries
    that include *target_platform*.  Only recipes that can build on
    the *host_platform* are returned.

    For example, the emsdk recipe declares
    ``cross_toolchain.target_platforms: [wasm]`` and has matrix entries
    for linux/macos/windows.  When building for wasm on linux, emsdk
    is discovered automatically.

    Returns toolchain recipes (not yet ordered).  The caller should
    pass the result through ``resolve_build_order`` with the host
    platform before building.
    """
    if target_platform == host_platform:
        return []

    toolchains: list[Recipe] = []
    for r in all_recipes:
        if target_platform not in r.cross_toolchain_targets:
            continue
        # Verify the toolchain can build on the host platform.
        if any(m.platform == host_platform for m in r.build_matrix):
            toolchains.append(r)
    return toolchains


def _collect_host_tools(
    target_recipes: list[Recipe],
    all_recipes: list[Recipe],
    target_platform: str,
    host_platform: str,
) -> list[Recipe]:
    """Identify host-tool recipes needed for cross-compilation.

    Combines two discovery mechanisms:

    1. **Toolchain discovery** — recipes that declare
       ``cross_toolchain.target_platforms`` matching the target are
       included automatically (e.g. emsdk for wasm).

    2. **Dependency walking** — transitive dependencies of target
       recipes that lack a target-platform matrix entry but have a
       host-platform entry are included as host tools.

    Returns a list of host-tool recipes (not yet ordered).  The caller
    should pass the result through ``resolve_build_order`` with the
    host platform before building.
    """
    if target_platform == host_platform:
        return []

    # 1. Toolchain discovery.
    toolchains = _discover_cross_toolchains(all_recipes, target_platform, host_platform)
    seen = {r.name for r in toolchains}

    # 2. Dependency-based discovery.
    all_by_name = {r.name: r for r in all_recipes}
    target_names = {r.name for r in target_recipes}

    needed_deps: set[str] = set()

    def _collect(name: str) -> None:
        if name in needed_deps:
            return
        needed_deps.add(name)
        if name not in all_by_name:
            return
        for dep in _dep_names(all_by_name[name], target_platform):
            _collect(dep)

    for r in target_recipes:
        for dep in _dep_names(r, target_platform):
            _collect(dep)

    for dep_name in needed_deps:
        if dep_name in target_names or dep_name in seen:
            continue
        if dep_name not in all_by_name:
            continue
        dep_recipe = all_by_name[dep_name]
        has_target = any(
            m.platform == target_platform or m.platform == "any" for m in dep_recipe.build_matrix
        )
        has_host = any(m.platform == host_platform for m in dep_recipe.build_matrix)
        if not has_target and has_host:
            toolchains.append(dep_recipe)
            seen.add(dep_name)

    # 3. Explicitly declared host tools that ALSO build for the target.
    #    Mechanism 2 only catches deps with NO target entry (cmake, ninja, ...).
    #    A recipe a target lists under ``depends.host_tools`` is meant to run on
    #    the BUILD machine even when it also has a target build: e.g. python312's
    #    wasm bundle is the target libpython, but VTK's Python-wrapping configure
    #    (find_package(Python3 Interpreter)) needs a NATIVE python3.12 whose
    #    version matches the target ABI. Resolve such recipes for the host
    #    platform too, so they build natively (into the build prefix) in addition
    #    to their target bundle. Without this the host tool is silently dropped
    #    and the cross build falls back to the runner's system python.
    for r in target_recipes:
        for ht_name in _dep_names_for_role(r, "host_tools", target_platform):
            if ht_name in seen:
                continue
            ht = all_by_name.get(ht_name)
            if ht is not None and any(m.platform == host_platform for m in ht.build_matrix):
                toolchains.append(ht)
                seen.add(ht_name)

    return toolchains


def _bootstrap_host_tools(all_recipes: list[Recipe], platform: str, link: str) -> list[Recipe]:
    """Host tools cvcpkg must build to package its own bundles for *platform*.

    These are packaging-time tools the builder itself invokes (as opposed to
    tools a recipe declares) and that cvcpkg should self-host rather than take
    from the build machine.  Currently just ``patchelf`` for shared builds on
    the platforms in ``SELF_HOSTED_PATCHELF_PLATFORMS``: the relocation pass
    rewrites every installed ``.so`` RPATH to ``$ORIGIN`` so bundles are
    relocatable, and building patchelf ourselves keeps that step from depending
    on a system install -- which the BSD builders do not have at all.

    Returned recipes are appended to the host-tool set so they build into the
    build prefix — ahead of the target recipes that get relocated.  Returns an
    empty list when the platform/link needs no bootstrap tool or the recipe is
    unavailable (relocation then falls back to a system patchelf, if any).
    """
    if platform_family(platform) in SELF_HOSTED_PATCHELF_PLATFORMS and link == "shared":
        patchelf = next((r for r in all_recipes if r.name == "patchelf"), None)
        if patchelf is not None:
            return [patchelf]
    return []


# Where packaging uses cvcpkg's own ``patchelf`` (recipes/patchelf, published
# for each of these) rather than whatever the build host has: the ELF platforms
# whose bundles get the build-time ``$ORIGIN`` pass (``_ELF_RPATH_PLATFORMS``)
# that cvcpkg builds patchelf for.  ``build`` bootstraps it as a host tool
# (_bootstrap_host_tools); a builder job installs it into the job's prefix with
# the job's dependencies (``builder run``).  Not NetBSD: there patchelf must not
# rewrite RPATHs at all (see _make_relocatable), and the in-place rewrite that
# does the job there needs no tool.
SELF_HOSTED_PATCHELF_PLATFORMS = frozenset({"linux", "freebsd"})


def _detect_arch_for_platform(platform: str) -> str:
    """Return the architecture string for a given platform."""
    if platform == "any":
        return "noarch"
    # wasi too: every wasi bundle is wasm32 (the fleet's jobs say so), and without it a local
    # `pack --platform wasi` or a `pack --from-prefix --platform wasi` was tagged with the host's
    # arch, which no `install --platform wasi --arch wasm32` ever matches.
    if platform in ("wasm", "wasm-mt", "wasi"):
        return "wasm32"
    from cvcpkg.platform import detect_arch

    return detect_arch()


def recipe_serves_platform(recipe: Recipe, platform: str) -> bool:
    """True when *recipe* can produce a bundle for *platform*.

    That is, its build matrix has an entry for *platform* itself or a
    ``platform: any`` entry (which serves every target without its own entry).
    A recipe that serves neither has no bundle for the target — the same test
    :func:`_collect_host_tools` uses to tell a cross-compilation host tool
    (cmake/ninja/…, which carry only host-platform entries) from a target
    library.
    """
    return any(m.platform == platform or m.platform == "any" for m in recipe.build_matrix)


def _serves_target_via_any(recipe: Recipe, platform: str, host_platform: str = "") -> bool:
    """True when *recipe*'s build for *platform* is driven by its ``any`` entry.

    Such a build publishes one noarch bundle shared by every target the ``any``
    entry serves; a target with its own matrix entry publishes under that
    target's own name.  See :func:`cvcpkg.platform.served_by_any_entry` for why
    this is decided per target rather than per recipe.
    """
    from cvcpkg.platform import served_by_any_entry

    del host_platform  # entry selection for identity keys off the target only
    return served_by_any_entry([m.platform for m in recipe.build_matrix], platform)


def _common_scripts_hash(recipes_dir: Path) -> str:
    """Compute a combined SHA-256 of all scripts in ``_common/``.

    Returns an empty string if the directory does not exist.  Files are
    processed in sorted order for determinism.
    """
    common = recipes_dir / "_common"
    if not common.is_dir():
        return ""
    h = hashlib.sha256()
    for p in sorted(common.iterdir()):
        if p.is_file():
            h.update(_sha256_file(p).encode())
    return h.hexdigest()


def chain_hash(
    recipe: Recipe,
    all_recipes: dict[str, Recipe],
    platform: str = "",
    *,
    _seen: set[str] | None = None,
    _common_hash: str | None = None,
) -> str:
    """Compute a transitive dependency chain hash for *recipe*.

    The hash covers the recipe's own ``recipe.yaml`` content, build
    scripts, patches, shared ``_common/`` helper scripts, and the
    ``recipe.yaml`` content of every transitive build dependency.  Two
    builds of the same recipe are binary-identical when their chain
    hashes match.

    Returns a hex-encoded SHA-256 digest.
    """
    if _seen is None:
        _seen = set()
    if recipe.name in _seen:
        return ""
    _seen.add(recipe.name)

    # Compute _common/ hash once and reuse for all recursive calls.
    if _common_hash is None:
        _common_hash = _common_scripts_hash(recipe.recipe_dir.parent)

    h = hashlib.sha256()
    # Include this recipe's own YAML content
    h.update(_sha256_file(recipe.recipe_dir / "recipe.yaml").encode())
    # Also include build scripts referenced by the recipe
    for me in recipe.build_matrix:
        script_path = recipe.recipe_dir / me.script
        if script_path.is_file():
            h.update(_sha256_file(script_path).encode())
    # Include patches
    for patch_name in recipe.patches:
        patch_path = recipe.recipe_dir / patch_name
        if patch_path.is_file():
            h.update(_sha256_file(patch_path).encode())
    # Include shared _common/ scripts
    if _common_hash:
        h.update(_common_hash.encode())
    # Recursively include dependency chain hashes (sorted for determinism)
    for dep_name in sorted(_dep_names(recipe, platform)):
        dep = all_recipes.get(dep_name)
        if dep is not None:
            dep_hash = chain_hash(
                dep, all_recipes, platform, _seen=_seen, _common_hash=_common_hash
            )
            if dep_hash:
                h.update(dep_hash.encode())
    return h.hexdigest()


def resolve_build_order(recipes: list[Recipe], platform: str = "") -> list[Recipe]:
    """Return *recipes* in topological (dependency-first) order.

    If *platform* is given, only dependencies that apply to that
    platform are considered when building the graph.

    Dependencies that are not in the candidate *recipes* list are
    silently skipped -- they are assumed to already exist in the
    prefix (e.g. host tools built automatically by ``build_all``
    before the target recipes).

    Raises ``RecipeError`` on dependency cycles.
    """
    by_name: dict[str, Recipe] = {r.name: r for r in recipes}
    visited: set[str] = set()
    in_stack: set[str] = set()
    order: list[Recipe] = []

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in in_stack:
            raise RecipeError(f"Dependency cycle detected involving '{name}'")
        if name not in by_name:
            # Not in our candidate set -- assumed pre-installed.
            return
        in_stack.add(name)
        for dep in _dep_names(by_name[name], platform):
            visit(dep)
        in_stack.discard(name)
        visited.add(name)
        order.append(by_name[name])

    for r in recipes:
        visit(r.name)
    return order


# ── Server cache helpers ────────────────────────────────────────


def _server_cache_probe(
    base_url: str,
    token: str,
    name: str,
    chain_hash_val: str,
    platform: str,
    arch: str,
    build_type: str,
    link: str,
    org: str,
    *,
    version: str = "",
) -> dict[str, Any] | None:
    """Query ``GET /v1/cache/status`` on the remote server.

    Returns the decoded JSON dict on cache hit, ``None`` on miss or
    any network error.

    With *version*, a chain-hash miss falls back to the published bundle of
    exactly that version for the same platform, arch, build type and link
    (``"via": "version"`` in the result).  A published version is immutable
    and publishing skips one that exists, so rebuilding it can only waste the
    build -- and the chain hash covers every ``_common/`` script, so one
    edited helper made every recipe miss: the 2026-10-16 linux/arm64 shards
    rebuilt about 330 recipes each, 310-330 of them already published, and
    since those versions were never pushed again their new chain hashes never
    reached the cache, so the next run would rebuild them all again.
    """
    import json
    import urllib.error
    import urllib.parse
    import urllib.request

    params = urllib.parse.urlencode(
        {
            "name": name,
            "chain_hash": chain_hash_val,
            "platform": platform,
            "arch": arch,
            "build_type": build_type,
            "link": link,
            "org": org,
        }
    )
    url = f"{base_url.rstrip('/')}/v1/cache/status?{params}"
    req = urllib.request.Request(url, method="GET")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            data = json.loads(resp.read())
            if data.get("hit"):
                return data
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        pass
    if version:
        return _server_published_probe(
            base_url, token, name, version, platform, arch, build_type, link, org
        )
    return None


def _server_published_probe(
    base_url: str,
    token: str,
    name: str,
    version: str,
    platform: str,
    arch: str,
    build_type: str,
    link: str,
    org: str,
) -> dict[str, Any] | None:
    """The non-yanked published bundle of *name* == *version* for this tuple, or None.

    Shaped like a ``/v1/cache/status`` hit (``archive_url``, ``sha256``), with
    ``"via": "version"``.  See :func:`_server_cache_probe`.
    """
    import json
    import urllib.error
    import urllib.parse
    import urllib.request

    url = f"{base_url.rstrip('/')}/v1/packages/{urllib.parse.quote(name)}"
    if org:
        url += "?" + urllib.parse.urlencode({"org": org})
    req = urllib.request.Request(url, method="GET")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            data = json.loads(resp.read())
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return None
    rows = data.get("packages", []) if isinstance(data, dict) else []
    for row in rows:
        if (
            isinstance(row, dict)
            and row.get("name", name) == name
            and row.get("version") == version
            and row.get("platform") == platform
            and row.get("arch") == arch
            and row.get("build_type", build_type) == build_type
            and row.get("link", link) == link
            and not row.get("yanked")
            and row.get("archive_url")
        ):
            return {
                "hit": True,
                "via": "version",
                "name": name,
                "version": version,
                "archive_url": row["archive_url"],
                "sha256": row.get("sha256", ""),
            }
    return None


def _server_cache_download(
    archive_url: str,
    token: str,
    dest: Path,
    expected_sha256: str = "",
) -> Path | None:
    """Download a cached archive from the server.

    Returns the local path on success, ``None`` on failure.
    """
    import urllib.error
    import urllib.request

    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(archive_url, method="GET")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310
            with open(dest, "wb") as f:
                while chunk := resp.read(1 << 16):
                    f.write(chunk)
    except (urllib.error.URLError, OSError):
        if dest.is_file():
            dest.unlink(missing_ok=True)
        return None

    if expected_sha256:
        actual = _sha256_file(dest)
        if actual != expected_sha256:
            dest.unlink(missing_ok=True)
            return None
    return dest


def _accept_server_hit(
    cache: Any,
    archive: Path,
    name: str,
    version: str,
    chain_hash_val: str,
    platform: str,
    arch: str,
    config: str,
    link: str,
) -> bool:
    """Store a server-cache download in the local *cache*; ``False`` if unusable.

    A download only counts as a hit once it restores.  The server holds
    whatever was published under that chain hash -- a packed bundle from
    ``pack-all``, a Windows ``.zip`` -- and one this host cannot extract must
    fall back to building the recipe, not abort the run.  Deletes *archive*
    when it is rejected.
    """
    srv_restore = Path(tempfile.mkdtemp(prefix="cvcpkg-srv-restore-"))
    try:
        cache.restore(archive, srv_restore)
        cache.store(srv_restore, name, version, chain_hash_val, platform, arch, config, link)
    except Exception as exc:  # noqa: BLE001 -- any failure here means "build it"
        print(f"  server cache archive unusable ({exc}); building instead")
        archive.unlink(missing_ok=True)
        return False
    finally:
        shutil.rmtree(srv_restore, ignore_errors=True)
    return True


def _record_manifest_in_prefix(
    recipe: Recipe,
    install_dir: Path,
    prefix: Path,
    platform: str,
    arch: str,
    config: str,
    link: str,
) -> None:
    """Give a recipe build_all merged into *prefix* the manifest a bundle would bring.

    A bundle installed from the catalog leaves
    ``share/libcvc-deps/<name>/manifest.yaml`` in the prefix; a recipe built and
    merged by build_all left none.  :func:`_runtime_dep_libraries` then could
    not tell a later recipe's runtime closure apart in a shared pack-all prefix
    and counted every library in it: gfortran's ``lib64/libgcc_s.so.1`` failed
    cmake and greenlet on linux/arm64 ("shipped in lib64/ but no RUNPATH entry
    reaches it"), neither of which depends on gfortran.  Kept when *install_dir*
    already has one (a server-cache bundle), skipped for a recipe that is never
    packed (``redistributable: false``), which keeps the old whole-prefix
    fallback for its dependents.
    """
    if not recipe.redistributable:
        return
    rel = Path("share") / "libcvc-deps" / recipe.name / "manifest.yaml"
    if (install_dir / rel).is_file():
        return
    try:
        manifest = generate_manifest(recipe, install_dir, platform, arch, config, link)
        (prefix / rel).parent.mkdir(parents=True, exist_ok=True)
        with open(prefix / rel, "w") as f:
            yaml.dump(manifest, f, default_flow_style=False, sort_keys=False)
    except (CvcpkgError, OSError) as exc:
        print(f"cvcpkg: WARNING: could not record {recipe.name}'s manifest in the prefix: {exc}")


def build_all(
    recipes_dir: Path | list[Path],
    *,
    platform: str = "",
    arch: str = "",
    config: str = "release",
    link: str = "shared",
    prefix: Path | None = None,
    keep_build_dir: bool = False,
    per_component: bool = False,
    host_platform: str = "",
    shard: tuple[int, int] | None = None,
    keep_going: bool = False,
    no_cache: bool = False,
    force_clean: bool = False,
    server_cache_url: str = "",
    server_cache_token: str = "",
    no_server_cache: bool = False,
    server_cache_org: str = "",
    work_dir_root: Path | None = None,
    cleanup_work_dirs: bool = True,
    build_prefix: Path | None = None,
    on_built: Callable[[BuildContext], None] | None = None,
) -> list[BuildContext]:
    """Build every recipe in dependency order into a shared *prefix*.

    *recipes_dir* may be a single path or a list of paths.  When
    multiple directories are given, later directories override
    earlier ones on name collisions (with a warning).

    *build_prefix*, when given, receives the build-dependency closure (host
    tools / cross-toolchains, and source packages staged under ``src/<name>``)
    instead of *prefix*, so the deliverable ships only the runtime closure.
    Defaults to *prefix* (no separation).

    When *per_component* is ``True``, each recipe is built into its
    own isolated install directory while using the shared *prefix*
    for finding previously-built dependencies via ``CVC_DEPS_PREFIX``.
    After each build, the install directory is merged into *prefix*
    so subsequent recipes can find the new files.  The returned
    ``BuildContext.install_dir`` points to the isolated per-recipe
    directory (useful for packaging only that recipe's files).

    When *cleanup_work_dirs* is ``False`` (default ``True``),
    per-component work directories are preserved after a successful
    build.  Callers that need the ``install_dir`` for subsequent
    staging (e.g. ``pack-all``) should pass ``False`` and clean up
    the directories themselves after use.

    Only recipes with a matrix entry for *platform* are built.
    When cross-compiling (target platform differs from the native
    host), dependencies that lack a target matrix entry but have a
    host-platform entry are automatically built as host tools first
    (e.g. emsdk when building for wasm on linux).

    *host_platform*, when given, identifies the build host for
    cross-compilation.  When omitted it is auto-detected via
    ``detect_platform()``.  It is forwarded to
    ``_select_matrix_entry`` so the correct build script is chosen
    for the current host OS.

    *shard*, when given as ``(index, total)``, partitions the recipe
    list by name hash.  Only recipes assigned to this shard are
    packaged (returned in contexts), but their dependencies are still
    built so they can link correctly.

    When *keep_going* is ``True``, build failures are caught and
    recorded instead of aborting immediately.  Recipes whose
    dependencies failed are skipped.  The returned list contains
    only successfully-built recipes; failures are collected in a
    ``failures`` attribute on the returned list (a
    ``list[BuildFailure]``).

    When *no_cache* is ``True``, the local build cache is bypassed
    entirely -- no lookups and no stores.

    When *force_clean* is ``True``, cache lookups are skipped (every
    recipe is rebuilt from source) but results are still stored in
    the cache for future runs.

    When *server_cache_url* is given, the builder queries the server
    for cached artifacts before building from source.  On a server
    cache hit the archive is downloaded, restored locally, and the
    local cache is populated.  *server_cache_token* provides the
    bearer token for authenticated servers.

    build_all never publishes: the build cache holds a raw install tree --
    no manifest, scripts still pointing at the build prefix -- and a catalog
    row made from it installs without its dependencies.  ``pack-all`` and
    ``build-all`` ``--server-cache-push`` pack each build and publish that.

    *on_built*, when given, is called with each assigned recipe's context as
    soon as that recipe is built, so a caller can pack and publish it while
    later recipes build: a run cut off by a timeout keeps everything it
    finished.  A :class:`BuildError`, :class:`PackError` or
    :class:`RecipeError` it raises is recorded as that recipe's failure when
    *keep_going* is set (the context is then left out of the result; its
    files are already in the prefix, so dependents still build), and
    propagates otherwise.

    *no_server_cache* disables server cache lookups.  *server_cache_org*
    scopes cache queries to a specific organization.

    *work_dir_root*, when given, is the parent directory in which
    per-recipe temporary work directories are created.  Otherwise
    the system temp directory (``$TMPDIR`` / ``/tmp``) is used.
    This allows developers to point builds at fast dedicated storage
    instead of the default system temp location.
    """
    if isinstance(recipes_dir, list):
        all_recipes = load_all_recipes(recipes_dir)
    else:
        all_recipes = list_recipes(recipes_dir)
    # Filter to recipes that have a matrix entry for this platform.
    # Recipes with platform="any" are included in every target platform
    # build since they contain platform-independent content.
    if not platform:
        platform = detect_platform()

    # Auto-detect host platform for cross-compilation support.
    native_platform = detect_platform()
    if not host_platform:
        host_platform = native_platform

    # Fail fast, before the first fetch: a haiku target this builder cannot
    # delegate fails EVERY recipe in the run, so finding that out after
    # downloading and patching the first one wastes the whole difference.
    from cvcpkg import haikuhost as _haikuhost

    _haikuhost.ensure_delegatable(platform, host_platform)

    candidates = [
        r
        for r in all_recipes
        if any(m.platform == platform or m.platform == "any" for m in r.build_matrix)
    ]
    skip = _not_applicable(candidates, platform, arch)
    recipes = [r for r in candidates if r.name not in skip]
    ordered = resolve_build_order(recipes, platform)

    # Identify host-tool recipes needed for cross-compilation.
    host_tool_recipes = _collect_host_tools(ordered, all_recipes, platform, host_platform)

    # Bootstrap cvcpkg's own packaging host tools (e.g. patchelf for linux
    # shared RPATH relocation) so packaging never depends on system installs.
    # These build into the build prefix before the target recipes they relocate.
    _existing_ht = {r.name for r in host_tool_recipes}
    for _bt in _bootstrap_host_tools(all_recipes, platform, link):
        if _bt.name not in _existing_ht:
            host_tool_recipes.append(_bt)
            _existing_ht.add(_bt.name)

    # Determine which recipes are assigned to this shard.
    if shard is not None:
        shard_idx, shard_total = shard
        assigned = {
            r.name
            for r in ordered
            if hashlib.md5(r.name.encode()).digest()[0] % shard_total == shard_idx
        }
        # Also include transitive deps of assigned recipes so they build.
        by_name = {r.name: r for r in ordered}
        needed: set[str] = set()

        def _collect_deps(name: str) -> None:
            if name in needed or name not in by_name:
                return
            needed.add(name)
            for dep in _dep_names(by_name[name], platform):
                _collect_deps(dep)

        for name in assigned:
            _collect_deps(name)
        # Build only what this shard needs, in topological order.
        ordered = [r for r in ordered if r.name in needed]
    else:
        assigned = {r.name for r in ordered}

    if prefix is None:
        prefix = _mkworkdir("cvcpkg-all-", work_dir_root)
        # A shared prefix we created ourselves is scratch, and it is the
        # longest-lived tree in the process: `cvcpkg build-all` merges every
        # component into it over hours.  Its top-level mtime stops advancing
        # once bin/ lib/ include/ exist, so without a heartbeat the disk reaper
        # reads it as abandoned and deletes the prefix the build is installing
        # into.  Released at the single return below.  If build_all raises
        # instead, the watch outlives the call: harmless, because it is one
        # entry on a shared daemon thread that drops any root once the
        # directory is gone, and `cvcpkg build-all` is a one-per-process CLI
        # entry point rather than something the long-lived builder daemon runs.
        watch(prefix, label="build-all")
    prefix = prefix.resolve()

    # Destination for the build-dependency closure (host tools / toolchains and
    # staged source packages).  Defaults to *prefix* -- i.e. no separation --
    # so callers that do not opt in keep the historical single-prefix layout.
    if build_prefix is not None:
        build_prefix = build_prefix.resolve()
    _bp = build_prefix or prefix
    _bp.mkdir(parents=True, exist_ok=True)

    # Placement by dependency edge applies here too.  build_all has no single
    # target, so the roots are the recipes nothing else depends on; anything
    # reachable from a root only via a build edge (e.g. a source package) is
    # build-time only and is staged into the build prefix rather than the
    # deliverable prefix.  With no separation this set is empty (legacy layout).
    _build_closure_names: set[str] = set()
    if build_prefix is not None and _bp != prefix:
        _by_name_all = {r.name: r for r in all_recipes}
        _depended: set[str] = set()
        for _r in all_recipes:
            _depended |= set(_dep_names(_r, platform))
        _roots = [r.name for r in all_recipes if r.name not in _depended]
        _, _build_closure_names = resolve_dep_closures(_roots, _by_name_all, platform)
        if _build_closure_names:
            print(f"cvcpkg: build closure -> {_bp}: {', '.join(sorted(_build_closure_names))}")

    # Prepare build cache (unless disabled).
    use_cache = not no_cache
    cache = None
    if use_cache:
        from cvcpkg.build_cache import BuildCache

        cache = BuildCache()
    all_recipe_map = {r.name: r for r in all_recipes}

    contexts: BuildAllResult = BuildAllResult()
    failures: list[BuildFailure] = []
    failed_names: set[str] = set()  # recipes that failed or were skipped
    cache_hits = 0

    # ── Build host tools for cross-compilation ──────────────────
    # When cross-compiling, host tools (e.g. emsdk for wasm) must be
    # built natively and installed into the prefix before any target
    # recipes.  They go through the same cache machinery as target
    # recipes but use the host platform for keys and build scripts.
    if host_tool_recipes:
        host_ordered = resolve_build_order(host_tool_recipes, host_platform)
        print(f"\ncvcpkg: building {len(host_ordered)} host tool(s) into the build prefix")
        for ht_recipe in host_ordered:
            ht_platform = host_platform
            ht_arch = _detect_arch_for_platform(ht_platform)

            # Cache lookup for the host tool.
            ht_chain_hash = ""
            ht_cached: Path | None = None
            if cache is not None:
                ht_chain_hash = chain_hash(ht_recipe, all_recipe_map, ht_platform)
                if not force_clean:
                    ht_cached = cache.lookup(ht_chain_hash, ht_platform, ht_arch, config, link)

            # Server cache lookup for host tool.
            ht_server_hit = False
            if (
                server_cache_url
                and not no_server_cache
                and not force_clean
                and ht_cached is None
                and ht_chain_hash
            ):
                probe = _server_cache_probe(
                    server_cache_url,
                    server_cache_token,
                    ht_recipe.name,
                    ht_chain_hash,
                    ht_platform,
                    ht_arch,
                    config,
                    link,
                    server_cache_org,
                    version=ht_recipe.full_version,
                )
                if probe is not None:
                    dl_url = probe.get("archive_url", "")
                    if dl_url:
                        if dl_url.startswith("/"):
                            dl_url = server_cache_url.rstrip("/") + dl_url
                        tmp_archive = Path(
                            tempfile.mktemp(
                                prefix=f"cvcpkg-srv-{ht_recipe.name}-",
                                suffix=".tar.gz",
                            )
                        )
                        result = _server_cache_download(
                            dl_url,
                            server_cache_token,
                            tmp_archive,
                            expected_sha256=probe.get("sha256", ""),
                        )
                        if result is not None and _accept_server_hit(
                            cache,
                            result,
                            ht_recipe.name,
                            ht_recipe.full_version,
                            ht_chain_hash,
                            ht_platform,
                            ht_arch,
                            config,
                            link,
                        ):
                            ht_cached = result
                            ht_server_hit = True

            print(f"\ncvcpkg: == {ht_recipe.name} ({ht_recipe.full_version}) [host tool] ==")

            if ht_cached is not None:
                cache_hits += 1
                label = "server cache" if ht_server_hit else "cache"
                print(f"  <- {label} hit ({ht_chain_hash[:12]}...)")
                cache.restore(ht_cached, _bp)
                _rewrite_pc_prefixes(_bp)
                _rewrite_script_prefixes(_bp)
                if ht_server_hit and ht_cached.is_file():
                    ht_cached.unlink(missing_ok=True)
            else:
                # Build host tool into isolated dir, then merge to prefix.
                ht_work = _mkworkdir(f"cvcpkg-{ht_recipe.name}-", work_dir_root)
                try:
                    ht_install = ht_work / "install"
                    ht_source = fetch_source(ht_recipe, ht_work, source_prefixes=(_bp, prefix))
                    if ht_recipe.patches:
                        apply_patches(ht_recipe, ht_source)
                    ht_ctx = BuildContext(
                        recipe=ht_recipe,
                        platform=ht_platform,
                        config=config,
                        link=link,
                        prefix=_bp,
                        source_dir=ht_source,
                        build_dir=ht_work / "build",
                        install_dir=ht_install,
                        work_dir=ht_work,
                        keep_build_dir=keep_build_dir,
                        build_prefix=build_prefix,
                    )
                    run_build(ht_ctx)
                    if ht_install.is_dir():
                        _merge_tree(ht_install, _bp)
                        _rewrite_pc_prefixes(_bp)
                        _rewrite_script_prefixes(_bp)
                    # Store in local cache.
                    if cache is not None and ht_chain_hash and ht_install.is_dir():
                        cache.store(
                            ht_install,
                            ht_recipe.name,
                            ht_recipe.full_version,
                            ht_chain_hash,
                            ht_platform,
                            ht_arch,
                            config,
                            link,
                        )
                except (BuildError, RecipeError):
                    if not keep_going:
                        raise
                    # Host tool failure is fatal for target recipes that
                    # depend on it, but keep-going lets us continue with
                    # recipes that don't need this tool.
                    print(f"\ncvcpkg: FAILED host tool {ht_recipe.name}")
                    failed_names.add(ht_recipe.name)
                    failures.append(
                        BuildFailure(
                            recipe_name=ht_recipe.name,
                            error=BuildError(f"host tool {ht_recipe.name} failed to build"),
                        )
                    )
                finally:
                    if not keep_build_dir and ht_work.is_dir():
                        shutil.rmtree(ht_work, ignore_errors=True)

    # ── Collect cross-toolchain env vars ─────────────────────────
    # Toolchain recipes (e.g. emsdk) declare ``cross_toolchain.env``
    # entries that should be set when building target-platform recipes.
    # Merge them all into a single dict that gets passed to every
    # target BuildContext.
    merged_toolchain_env: dict[str, str] = {}
    for ht in host_tool_recipes:
        for var, tpl in ht.cross_toolchain_env.items():
            merged_toolchain_env[var] = tpl

    # ── Build target-platform recipes ──────────────────────────
    for recipe in ordered:
        # Check if any dependency already failed.
        dep_names = _dep_names(recipe, platform)
        failed_deps = [d for d in dep_names if d in failed_names]
        if failed_deps and keep_going:
            msg = f"skipped (dependency failed: {', '.join(failed_deps)})"
            print(f"\ncvcpkg: == {recipe.name} ({recipe.full_version}) -- {msg} ==")
            failed_names.add(recipe.name)
            failures.append(
                BuildFailure(
                    recipe_name=recipe.name,
                    error=BuildError(msg),
                    skipped=True,
                )
            )
            continue

        is_assigned = recipe.name in assigned
        label = "" if is_assigned else " (dep)"
        print(f"\ncvcpkg: == {recipe.name} ({recipe.full_version}){label} ==")

        # When this target is served by the recipe's `any` entry, use
        # "any"/"noarch" so a single cache entry is shared across every target
        # that entry covers.  A target with its own entry keeps its own key.
        eff_platform = "any" if _serves_target_via_any(recipe, platform) else platform
        eff_arch = _detect_arch_for_platform(eff_platform)
        # ... and likewise none/none for its config/link, built as release/shared
        # whatever variant this pass is for.
        eff_config, eff_link = variant_for(
            eff_platform, eff_arch, config, link, neutral=recipe.variant_neutral
        )
        build_config, build_link = (
            NEUTRAL_BUILD_VARIANT if eff_config == NEUTRAL_CONFIG else (config, link)
        )

        # Build cache lookup.
        recipe_chain_hash = ""
        cached_archive: Path | None = None
        if cache is not None:
            recipe_chain_hash = chain_hash(recipe, all_recipe_map, eff_platform)
            if not force_clean:
                cached_archive = cache.lookup(
                    recipe_chain_hash, eff_platform, eff_arch, eff_config, eff_link
                )

        # Server cache lookup (when local cache misses).
        server_hit = False
        use_server = (
            server_cache_url
            and not no_server_cache
            and not force_clean
            and cached_archive is None
            and recipe_chain_hash
        )
        if use_server:
            probe = _server_cache_probe(
                server_cache_url,
                server_cache_token,
                recipe.name,
                recipe_chain_hash,
                eff_platform,
                eff_arch,
                eff_config,
                eff_link,
                server_cache_org,
                version=recipe.full_version,
            )
            if probe is not None:
                dl_url = probe.get("archive_url", "")
                if dl_url:
                    # Make relative archive_url absolute.
                    if dl_url.startswith("/"):
                        dl_url = server_cache_url.rstrip("/") + dl_url
                    tmp_archive = Path(
                        tempfile.mktemp(
                            prefix=f"cvcpkg-srv-{recipe.name}-",
                            suffix=".tar.gz",
                        )
                    )
                    result = _server_cache_download(
                        dl_url,
                        server_cache_token,
                        tmp_archive,
                        expected_sha256=probe.get("sha256", ""),
                    )
                    if result is not None and _accept_server_hit(
                        cache,
                        result,
                        recipe.name,
                        recipe.full_version,
                        recipe_chain_hash,
                        eff_platform,
                        eff_arch,
                        eff_config,
                        eff_link,
                    ):
                        cached_archive = result
                        server_hit = True
                        if probe.get("via") == "version":
                            print(f"  <- published {recipe.name}=={recipe.full_version} (server)")
                        else:
                            print(f"  <- server cache hit ({recipe_chain_hash[:12]}...)")

        # Build-closure recipes stage into the build prefix; everything else
        # into the deliverable prefix.
        _dest = _bp if recipe.name in _build_closure_names else prefix
        work_dir = prefix  # default; overridden for per_component builds
        try:
            if cached_archive is not None:
                # Cache hit -- restore artifacts instead of building.
                cache_hits += 1
                if not server_hit:
                    print(f"  <- cache hit ({recipe_chain_hash[:12]}...)")
                if per_component:
                    work_dir = _mkworkdir(f"cvcpkg-{recipe.name}-", work_dir_root)
                    install_dir = work_dir / "install"
                    cache.restore(cached_archive, install_dir)
                    ctx = BuildContext(
                        recipe=recipe,
                        platform=platform,
                        config=build_config,
                        link=build_link,
                        prefix=prefix,
                        source_dir=work_dir / "source",
                        build_dir=work_dir / "build",
                        install_dir=install_dir,
                        work_dir=work_dir,
                        keep_build_dir=keep_build_dir,
                        host_platform=host_platform,
                        cross_toolchain_env=merged_toolchain_env,
                        build_prefix=build_prefix,
                    )
                    if install_dir.is_dir():
                        # symlinks=True: preserve version/convenience symlinks and
                        # don't choke on dangling ones (e.g. ncurses' lib/libpanel
                        # on macOS). Matches the staging copy.
                        _merge_tree(install_dir, _dest)
                        _rewrite_pc_prefixes(_dest)
                        _rewrite_script_prefixes(_dest)
                        # A server-cache bundle brought its manifest; a local
                        # cache entry is a raw install tree without one.
                        _record_manifest_in_prefix(
                            recipe, install_dir, _dest, eff_platform, eff_arch, eff_config, eff_link
                        )
                else:
                    cache.restore(cached_archive, _dest)
                    _rewrite_pc_prefixes(_dest)
                    _rewrite_script_prefixes(_dest)
                    ctx = BuildContext(
                        recipe=recipe,
                        platform=platform,
                        config=build_config,
                        link=build_link,
                        prefix=prefix,
                        source_dir=prefix,
                        build_dir=prefix,
                        install_dir=prefix,
                        work_dir=prefix,
                        keep_build_dir=keep_build_dir,
                        host_platform=host_platform,
                        cross_toolchain_env=merged_toolchain_env,
                        build_prefix=build_prefix,
                    )
            elif per_component:
                work_dir = _mkworkdir(f"cvcpkg-{recipe.name}-", work_dir_root)
                install_dir = work_dir / "install"
                source_dir = fetch_source(recipe, work_dir, source_prefixes=(_bp, prefix))
                if recipe.patches:
                    apply_patches(recipe, source_dir)
                ctx = BuildContext(
                    recipe=recipe,
                    platform=platform,
                    config=build_config,
                    link=build_link,
                    prefix=prefix,
                    source_dir=source_dir,
                    build_dir=work_dir / "build",
                    install_dir=install_dir,
                    work_dir=work_dir,
                    keep_build_dir=keep_build_dir,
                    host_platform=host_platform,
                    cross_toolchain_env=merged_toolchain_env,
                    build_prefix=build_prefix,
                )
                run_build(ctx)
                if recipe.test_script:
                    run_test(ctx)
                if recipe.vm_test:
                    run_vm_test(ctx)
                # Merge this recipe's install into the shared prefix so
                # subsequent recipes can find it via CVC_DEPS_PREFIX.
                if install_dir.is_dir():
                    # Merge, not copytree: robust to dangling AND already-existing
                    # symlinks in the shared prefix (ncurses lib/libpanel;
                    # python bin/2to3 shared across python3xx versions).
                    _merge_tree(install_dir, _dest)
                    _rewrite_pc_prefixes(_dest)
                    _rewrite_script_prefixes(_dest)
                    _record_manifest_in_prefix(
                        recipe, install_dir, _dest, eff_platform, eff_arch, eff_config, eff_link
                    )
                # Store in build cache.
                if cache is not None and recipe_chain_hash and install_dir.is_dir():
                    cache.store(
                        install_dir,
                        recipe.name,
                        recipe.full_version,
                        recipe_chain_hash,
                        eff_platform,
                        eff_arch,
                        eff_config,
                        eff_link,
                    )
            else:
                ctx = build_recipe(
                    recipe.recipe_dir,
                    platform=platform,
                    config=build_config,
                    link=build_link,
                    prefix=_dest,
                    keep_build_dir=keep_build_dir,
                    host_platform=host_platform,
                    work_dir_root=work_dir_root,
                    cross_toolchain_env=merged_toolchain_env,
                    build_prefix=build_prefix,
                )
            # Only include assigned recipes in contexts (for packaging).
            if is_assigned:
                if on_built is None:
                    contexts.append(ctx)
                elif server_hit:
                    # Restored from a bundle the server already has: packing it
                    # again can only be skipped at publish ("already on
                    # server"), and its pack-time gates judge a bundle an older
                    # builder made -- linux/arm64's published gstreamer and
                    # openssh failed them and were marked FAILED, which can
                    # skip their dependents.
                    print(f"  {recipe.name} is on the server already; not re-packed")
                else:
                    try:
                        on_built(ctx)
                    except (BuildError, PackError, RecipeError) as exc:
                        if not keep_going:
                            raise
                        print(f"\ncvcpkg: FAILED {recipe.name} (after building): {exc}")
                        failures.append(BuildFailure(recipe_name=recipe.name, error=exc))
                    else:
                        contexts.append(ctx)
        except (BuildError, RecipeError) as exc:
            if not keep_going:
                raise
            print(f"\ncvcpkg: FAILED {recipe.name}: {exc}")
            failed_names.add(recipe.name)
            failures.append(BuildFailure(recipe_name=recipe.name, error=exc))
        finally:
            # Clean up server-downloaded temp archive.
            if server_hit and cached_archive is not None and cached_archive.is_file():
                cached_archive.unlink(missing_ok=True)
            # Clean up per-component work directory (source, install, staging).
            # When cleanup_work_dirs is False the caller is responsible for
            # removing work directories after it is done with them (e.g.
            # pack-all needs the install_dir for staging).
            if (
                cleanup_work_dirs
                and per_component
                and not keep_build_dir
                and work_dir != prefix
                and work_dir.is_dir()
            ):
                shutil.rmtree(work_dir, ignore_errors=True)

    if failures:
        print(f"\ncvcpkg: {len(contexts)} succeeded, {len(failures)} failed:")
        for f in failures:
            status = "SKIPPED (dep)" if f.skipped else "FAILED"
            print(f"  {status}: {f.recipe_name} -- {f.error}")
    else:
        cache_msg = f" ({cache_hits} cache hits)" if cache_hits else ""
        print(f"\ncvcpkg: all {len(contexts)} components built into {prefix}{cache_msg}")

    # Work has stopped, so stop claiming the prefix is alive.  The final beat
    # unwatch() emits resets the tree's age to *now*, which is what the reaper
    # should count from if this process dies before anything cleans up.
    unwatch(prefix)

    # Attach failures to the returned list for callers to inspect.
    contexts.failures = failures
    return contexts


def find_recipes_dir() -> Path:
    """Locate the recipes/ directory.

    Search order:
    0. A frozen single-binary bundle (PyInstaller/onefile): the recipes
       embedded in the binary (see :mod:`cvcpkg.bundled_recipes`), or ones
       shipped as data under ``sys._MEIPASS`` by older specs.
    1. Bundled recipes shipped inside the installed package.
    2. Walk up from the package source to find a repo checkout.
    3. Fallback: recipes/ in the current working directory.
    """
    # 0. Frozen single-binary.  The spec embeds the standard recipes in the
    #    binary, so a self-contained `cvcpkg` discovers them with no
    #    --recipes-dir; they are unpacked once per version into the cache.
    from cvcpkg.bundled_recipes import embedded_recipes_dir

    embedded = embedded_recipes_dir()
    if embedded is not None:
        return embedded
    #    A spec that shipped them as data left them unpacked under
    #    sys._MEIPASS.  Both layouts are accepted: <_MEIPASS>/cvcpkg/recipes
    #    (data mirrors the package) and <_MEIPASS>/recipes.
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        for cand in (Path(meipass) / "cvcpkg" / "recipes", Path(meipass) / "recipes"):
            if cand.is_dir() and (cand / "_common").is_dir():
                return cand
    # 1. Bundled recipes (installed via pip)
    bundled = Path(__file__).resolve().parent / "recipes"
    if bundled.is_dir() and (bundled / "_common").is_dir():
        return bundled
    # 2. Walk up from the cvcpkg package to find the repo
    pkg_dir = Path(__file__).resolve().parent
    for ancestor in pkg_dir.parents:
        candidate = ancestor / "recipes"
        if candidate.is_dir() and (candidate / "_common").is_dir():
            return candidate
    # 3. Fallback: CWD
    candidate = Path.cwd() / "recipes"
    if candidate.is_dir():
        return candidate
    raise RecipeError("Cannot locate recipes/ directory")


def cwd_recipes_overlay(existing: Iterable[Path] = ()) -> Path | None:
    """Return ``$CWD/recipes`` when it is a usable recipe overlay, else None.

    A repo root that carries a ``recipes/`` directory with at least one
    ``*/recipe.yaml`` is treated as an implicit ``--recipes-dir`` overlay, so a
    one-shot ``cvcpkg build <name>`` (or ``validate``) run from that root finds
    the repo-local recipe with no flag.  Placed LAST on the search path, it wins
    over the bundled default on name conflicts (later dirs win).

    Returns None when there is no such directory, it holds no recipe, or it is
    already present in *existing* (compared resolved, so it is never added
    twice — e.g. when ``find_recipes_dir()`` already resolved to it via its
    step-2 walk-up or step-3 CWD fallback).
    """
    cwd_recipes = (Path.cwd() / "recipes").resolve()
    if not cwd_recipes.is_dir():
        return None
    has_recipe = any(
        (child / "recipe.yaml").is_file() for child in cwd_recipes.iterdir() if child.is_dir()
    )
    if not has_recipe:
        return None
    if cwd_recipes in {Path(p).resolve() for p in existing}:
        return None
    return cwd_recipes


def list_recipes(recipes_dir: Path | None = None) -> list[Recipe]:
    """Load all recipes from a single recipes/ directory."""
    if recipes_dir is None:
        recipes_dir = find_recipes_dir()
    recipes = []
    for child in sorted(recipes_dir.iterdir()):
        recipe_yaml = child / "recipe.yaml"
        if child.is_dir() and recipe_yaml.is_file():
            recipes.append(Recipe.load(child))
    return recipes


def load_all_recipes(recipe_dirs: list[Path]) -> list[Recipe]:
    """Load recipes from multiple directories, with conflict detection.

    Directories listed later take precedence: if two directories both
    contain a recipe with the same name, the one from the later
    directory wins and a warning is printed.

    Raises ``RecipeError`` if *recipe_dirs* is empty.
    """
    if not recipe_dirs:
        raise RecipeError("No recipe directories specified")
    by_name: dict[str, Recipe] = {}
    for rdir in recipe_dirs:
        for child in sorted(rdir.iterdir()):
            recipe_yaml = child / "recipe.yaml"
            if child.is_dir() and recipe_yaml.is_file():
                recipe = Recipe.load(child)
                if recipe.name in by_name:
                    prev = by_name[recipe.name]
                    print(
                        f"cvcpkg: warning: recipe '{recipe.name}' from "
                        f"{recipe.recipe_dir} overrides {prev.recipe_dir}"
                    )
                by_name[recipe.name] = recipe
    return sorted(by_name.values(), key=lambda r: r.name)


def _slot_providers(slots: set[str], recipe_dirs: list[Path]) -> dict[str, set[str]]:
    """Map each slot in *slots* to the package names providing it."""
    providers: dict[str, set[str]] = {s: set() for s in slots}
    for rdir in recipe_dirs:
        if not rdir.is_dir():
            continue
        for child in sorted(rdir.iterdir()):
            if not (child / "recipe.yaml").is_file():
                continue
            try:
                r = Recipe.load(child)
            except Exception:
                continue
            for slot in slots.intersection(r.provides):
                providers[slot].add(r.name)
    return providers


def collect_recipe_conflicts(
    names: list[str],
    recipe_dirs: list[Path],
) -> dict[str, list[str]]:
    """Return a ``{package_name: [conflicting_package, ...]}`` mapping.

    Covers two sources:

    * explicit ``conflicts:`` on the recipes named in *names*;
    * ``provides:`` slots — every package providing a slot is mutually
      exclusive with every other provider of that slot.

    The slot form exists because explicit ``conflicts:`` must be declared
    symmetrically (each of a pair naming the other), and nothing enforces
    that.  A one-sided declaration only fires in one direction: this
    function loads recipes for the packages *being installed*, so if A
    declares B but B does not declare A, installing B onto an existing A
    sails through.  For a mutually exclusive *group* of n packages, the
    pairwise form needs n*(n-1) declarations all kept in sync by hand;
    a slot needs n, and cannot be asymmetric by construction.

    Packages whose recipe cannot be found in *recipe_dirs* are silently
    skipped so the function is safe to call when a recipe directory is
    not available.
    """
    conflicts: dict[str, list[str]] = {}
    slots_of: dict[str, set[str]] = {}

    for rdir in recipe_dirs:
        for name in names:
            recipe_yaml = rdir / name / "recipe.yaml"
            if recipe_yaml.is_file():
                try:
                    r = Recipe.load(rdir / name)
                except Exception:
                    continue
                if r.conflicts:
                    conflicts.setdefault(name, []).extend(r.conflicts)
                if r.provides:
                    slots_of.setdefault(name, set()).update(r.provides)

    # Resolve slots to their other providers.  Only scan every recipe when
    # something being installed actually claims a slot — most do not.
    wanted = {s for slots in slots_of.values() for s in slots}
    if wanted:
        providers = _slot_providers(wanted, recipe_dirs)
        for name, slots in slots_of.items():
            for slot in slots:
                for other in providers.get(slot, ()):
                    if other != name:
                        conflicts.setdefault(name, []).append(other)

    return {k: sorted(set(v)) for k, v in conflicts.items()}


# ── Revision bumping ───────────────────────────────────────────


def get_reverse_deps(
    recipes: list[Recipe],
    platform: str = "",
) -> dict[str, set[str]]:
    """Build a reverse dependency map: package → set of direct dependants.

    Each key is a recipe name; its value is the set of recipe names
    that list it as a build or host-tool dependency.
    """
    reverse: dict[str, set[str]] = {}
    for r in recipes:
        for dep_name in _dep_names(r, platform):
            reverse.setdefault(dep_name, set()).add(r.name)
    return reverse


def get_downstream(
    name: str,
    recipes: list[Recipe],
    platform: str = "",
) -> list[str]:
    """Return all recipes that transitively depend on *name*.

    The returned list is in topological (dependency-first) order so
    that a caller can bump revisions leaf-to-root.
    """
    reverse = get_reverse_deps(recipes, platform)
    visited: set[str] = set()
    result: list[str] = []

    def walk(n: str) -> None:
        for dependent in sorted(reverse.get(n, ())):
            if dependent not in visited:
                visited.add(dependent)
                walk(dependent)
                result.append(dependent)

    walk(name)
    return result


def _bump_revision_in_yaml(recipe_yaml: Path, new_revision: int) -> None:
    """Edit the ``cvc_revision`` field in a recipe.yaml in-place.

    Uses a regex replacement so comments and formatting are preserved.
    If there is no ``cvc_revision`` line, one is inserted after the
    ``upstream_version`` line.
    """
    import re

    text = recipe_yaml.read_text()
    pattern = re.compile(r"^(\s*cvc_revision\s*:\s*)\d+", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(rf"\g<1>{new_revision}", text)
    else:
        # Insert after upstream_version line
        uv_pattern = re.compile(r"^(\s*upstream_version\s*:.*\n)", re.MULTILINE)
        m = uv_pattern.search(text)
        if m:
            indent = re.match(r"\s*", m.group(1)).group()  # type: ignore[union-attr]
            insertion = f"{indent}cvc_revision: {new_revision}\n"
            text = text[: m.end()] + insertion + text[m.end() :]
        else:
            raise RecipeError(f"Cannot find upstream_version in {recipe_yaml}")
    recipe_yaml.write_text(text)


def rev_bump(
    name: str,
    recipes_dir: Path,
    *,
    platform: str = "",
    cascade: bool = True,
    revision_for: Callable[[Recipe], int] | None = None,
) -> list[tuple[str, int, int]]:
    """Bump ``cvc_revision`` for a recipe and its downstream dependents.

    Returns a list of ``(recipe_name, old_revision, new_revision)``
    tuples for every recipe that was modified.

    When *cascade* is ``True`` (the default), all transitive
    dependents also have their revisions bumped so that consumers
    pick up the patched dependency tree.

    By default each target is bumped by one.  Pass *revision_for* to choose
    the new revision per recipe — e.g. a published-aware resolver that returns
    ``max(recipe_floor, highest_published + 1)`` (``cvcpkg cascade-bump``).
    A target whose resolved revision does not exceed its current one is left
    untouched and omitted from the result (its committed revision is already
    unpublished, so no bump is needed to republish it).
    """
    recipes = list_recipes(recipes_dir)
    by_name = {r.name: r for r in recipes}

    if name not in by_name:
        raise RecipeError(f"Recipe '{name}' not found in {recipes_dir}")

    targets = [name]
    if cascade:
        targets.extend(get_downstream(name, recipes, platform))

    bumped: list[tuple[str, int, int]] = []
    for target_name in targets:
        recipe = by_name[target_name]
        old_rev = recipe.cvc_revision
        if revision_for is None:
            new_rev = old_rev + 1
        else:
            new_rev = revision_for(recipe)
            if new_rev <= old_rev:
                # Already unpublished at its committed revision — nothing to do.
                continue
        recipe_yaml = recipe.recipe_dir / "recipe.yaml"
        _bump_revision_in_yaml(recipe_yaml, new_rev)
        bumped.append((target_name, old_rev, new_rev))

    return bumped
