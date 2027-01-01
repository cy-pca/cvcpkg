# Authoring recipes

A **recipe** tells cvcpkg how to build one component from upstream source.
Recipes live in `recipes/<name>/` and consist of a `recipe.yaml` plus one
or more build scripts. This guide walks through creating one.

## Recipe ownership — where a recipe lives

**A project owns the cvcpkg recipe for its own package, in its own repository.**
This repo's `recipes/` set is the **shared dependency ecosystem** — the
third-party libraries and toolchains that many CVC projects consume (Boost,
Qt6, VTK, CGAL, HDF5, the CUDA-math libs, the Python interpreters, …).

- **First-party CVC packages carry their own recipe.** `libcvc`, `volrover`,
  and `grl-snam` each keep their cvcpkg recipe under a `cvcpkg/recipes/<name>/`
  directory in *their* repo, next to a publish workflow, and publish under the
  `cvc` organization. Do **not** add them here.
- **This repo holds the dependency stack** that those packages build against.
- Consume a project-owned recipe with the `--recipes-dir` overlay
  (`cvcpkg <cmd> --recipes-dir cvcpkg/recipes …`); cvcpkg merges overlays over
  the shared set, later directories winning. Same-named recipes across dirs
  warn (later wins); `cvcpkg validate --strict-duplicates` makes it fatal.

Rationale: a package's build definition belongs with the package it builds, so
it versions and releases together and its maintainers own it — the dependency
ecosystem here stays a clean, shared foundation rather than a dumping ground
for every downstream project.

## Scaffold with `cvcpkg init`

The fastest start is the scaffolder:

```bash
cvcpkg init mylib --build-system cmake \
    --version 1.2.3 \
    --url https://example.org/mylib-1.2.3.tar.gz
```

This creates `recipes/mylib/` with a schema-valid `recipe.yaml`, a
`build.sh` (and, for CMake, a `build.ps1`) that source the shared build
helpers. Supported build systems: `cmake`, `meson`, `autotools`.

Then fill in the `TODO` placeholders (source SHA-256, dependencies, package
globs) and validate:

```bash
python packaging/validate.py recipes/mylib
```

## Generate from an existing project with `cvcpkg generate`

Where `init` leaves every field a `TODO`, `cvcpkg generate` starts from a
project that already builds:

```bash
cvcpkg generate ../mylib          # detect and write recipes/mylib/
cvcpkg generate . --dry-run       # print what it would write
```

It detects the build system — CMake, Meson, Autotools, a plain Makefile, or
Python packaging (PEP 621 `pyproject.toml`, Poetry, `setup.cfg`) — reads the
metadata the project already declares (name, version, description, homepage,
license, dependencies) and writes a `recipe.yaml` with those fields filled
in, plus a matching `build.sh` (and a `build.ps1` for CMake and Python
projects, the two with a Windows story out of the box). A git checkout also
gets its `source:` block prefilled from the `origin` remote and current
commit. If a project carries both a `CMakeLists.txt` and a `pyproject.toml`
(scikit-build, pybind11), Python wins: that is the entry point that installs
the importable package.

Two rules shape the output:

- **It never emits a dependency that does not resolve.** Detected dependency
  names (CMake packages, pkg-config modules, PyPI names) are matched against
  the recipe set cvcpkg can actually resolve — including `provides` slots —
  and anything unmatched becomes a commented suggestion, so the result
  passes `cvcpkg validate` as generated.
- **Anything the project did not state is written as a `TODO`**, so guesses
  surface in review instead of silently shipping a wrong value.

Everything that resolves is filed under `depends.build`, with `runtime` left
empty — review that split before publishing: a library the project links
against belongs in `depends.runtime` or it will not ship (see
[key fields](#key-fields)). Note also that a generated Python recipe builds
the project tree with `pip install . --no-deps`; a package headed for the
shared per-interpreter `-cpXXX` matrix uses the `python_wheel` /
`python_sdist` model from [python-wheels.md](python-wheels.md) instead.

| Flag | Meaning |
|------|---------|
| `--build-system {auto,cmake,autotools,meson,make,python}` | Override detection (default `auto`). |
| `--name` | Recipe name (default: the project's own). |
| `--dir` | Recipes directory to create the recipe in (default `recipes`). |
| `--recipes-dir` | Recipe directory to resolve detected dependencies against (repeatable). |
| `--no-default-recipes` | Do not consult the default recipe set when resolving dependencies. |
| `--dry-run` | Print the recipe instead of writing it. |
| `--force` | Overwrite an existing recipe directory. |

If no build system can be detected, the command fails and names the marker
files it looked for — pass `--build-system` to force one, or fall back to
`cvcpkg init` for a blank scaffold.

## `recipe.yaml` structure

```yaml
schema_version: 1

recipe:
  name: mylib               # lowercase, digits, hyphens; starts with a letter
  upstream_version: "1.2.3"
  cvc_revision: 1           # bump when you change the build without a new upstream version
  maintainer: "Your Name"
  license: MIT              # SPDX expression
  homepage: https://example.org/
  description: >-
    One-line description of the component.
  tags: [math]

source:
  type: tarball             # tarball | git | vendored | prebuilt | none | ...
  url: https://example.org/mylib-1.2.3.tar.gz
  sha256: "…64 hex chars…"  # verified on download
  strip_components: 1

patches: []                 # patch files applied with patch -p1, in order

depends:
  build: []                 # needed only to build
  runtime:                  # needed at runtime (recorded in the manifest)
    - name: zlib
      version: "^1.3"
  host_tools:               # tools that must be on PATH during the build
    - cmake
    - ninja

build:
  matrix:
    - platform: linux
      script: build.sh
    - platform: macos
      script: build.sh
    - platform: windows
      script: build.ps1

package:
  files:                    # globs (relative to the install prefix) to ship
    - include/
    - lib/libmylib.*
  cmake_packages:           # optional: CMake targets this component provides
    - { name: mylib, targets: ["mylib::mylib"] }
  pkg_config:               # optional: pkg-config modules shipped
    - mylib
```

The authoritative schema is
[`src/cvcpkg/schemas/recipe-schema.yaml`](../src/cvcpkg/schemas/recipe-schema.yaml)
(it ships inside the `cvcpkg` package); `cvcpkg validate` — and its shim
`packaging/validate.py` — enforce it in CI. A downstream project can validate
its own recipes with `cvcpkg validate ./cvcpkg/recipes/<name>` or
`cvcpkg validate --recipes-dir cvcpkg/recipes`, no libcvc-deps checkout required.

### Key fields

- **`cvc_revision`** — the cvcpkg-specific build revision. The published
  version is `"<upstream_version>+cvc.<cvc_revision>"`. Bump it when you
  change the build for the same upstream version; `cvcpkg upgrade` treats a
  higher `+cvc.N` as newer. You rarely need to edit this by hand for a
  republish: `cvcpkg pack --bump` stamps the next free revision above what is
  already published at pack time (leaving the recipe untouched), and
  `cvcpkg cascade-bump <name>` rewrites it for a package and its dependents when
  you *do* want the bump committed. See
  [revision-bump-cascade.md](roadmap/revision-bump-cascade.md).
- **`depends.runtime` vs `depends.build`** — this split decides **placement**,
  so file deps carefully. Runtime deps are recorded in the manifest and
  installed into the deliverable install prefix (they ship); build deps go to
  the build prefix and are stripped on install unless `--keep-build-prefix`.
  A build-only tool filed under `runtime` will wrongly ship; a linked library
  filed under `build` will wrongly not ship. `platforms: [linux, macos]` on a
  dep scopes it. A recipe with a non-empty `depends.build` must also have a
  `depends.runtime` key, `runtime: []` when the package needs nothing at run
  time, and `cvcpkg validate` fails without it. When the key is missing,
  publish records the build deps as the bundle's runtime deps, so every
  install pulls in the build's tools and source packages. (Published rows of
  f2c listed `f2c-src`, and xkbcommon's listed meson, ninja and bison.)
- **`package.files`** — glob patterns DECLARING what the bundle ships. They do
  **not** select it: `stage_bundle` archives the entire `$CVC_INSTALL_DIR` tree,
  so anything the build installs ships whether or not it is listed here. To keep
  something OUT of a bundle, delete it from `$CVC_INSTALL_DIR` at the end of the
  build script — 35 recipes already do exactly that, and their comments say why.
  What the list IS for: `cvcpkg pack` verifies every entry against the staged
  tree and FAILS when one matches nothing, because an entry matching nothing
  means the build did not produce something the recipe claims to ship. (libcvc
  shipped twice declaring `lib/libxmlrpc*` while `CVC_USING_XMLRPC` was off.)
  Unix/MSVC spelling pairs (`lib/libfoo*` beside `lib/foo*`) count as one
  requirement, and entries locked to another platform by extension (`.dll`,
  `.lib`, `.exe`, `.dylib`) are skipped off-platform. `--no-strict-globs` or
  `CVCPKG_STRICT_GLOBS=0` downgrades the failure to a warning.
  Use `lib/*/…` variants to catch Debian multiarch paths (e.g.
  `lib/x86_64-linux-gnu/`).
- **Relocatability** — a bundle is unpacked into an arbitrary prefix, so every
  path the dynamic loader follows must be loader-relative or belong to the OS.
  After the build, cvcpkg rewrites what it can: RPATHs into this build's own
  deps/install prefixes become `$ORIGIN/…` (ELF) or `@loader_path/…` (macOS),
  in `bin/` as well as `lib/`; absolute macOS references to a dylib the bundle
  or a dependency ships become `@rpath/<leaf>`. `cvcpkg pack` then reads every
  ELF/Mach-O object it is about to archive and FAILS if any RUNPATH/RPATH,
  NEEDED, LC_RPATH or LC_*_DYLIB still points into a build machine (a job's
  scratch prefix, `/tmp`, a CI workspace) or — on macOS — anywhere outside
  `/usr/lib` and `/System` (Homebrew, MacPorts). On linux, a library the
  bundle or one of its runtime deps ships must also be reachable through the
  object's own `$ORIGIN` RUNPATH (the pass adds missing entries with patchelf);
  otherwise the loader quietly takes the host's copy. Only the runtime closure
  counts — `depends.runtime` and what those packages require in turn, read
  from their installed manifests. Build dependencies share the job's prefix but
  are not installed beside the bundle, so their libraries (the gfortran
  toolchain's `lib64/libgcc_s.so.1`) are never reached for. On every platform,
  a library an object loads by name must be shipped by the bundle or that
  closure, or belong to the OS: a Mach-O `@rpath/` load neither carries fails
  the pack, and so does an ELF NEEDED name that only some other package in the
  build prefix ships (`libc.so.6`, `libgcc_s.so.1` and the rest of what the OS
  provides are never reported). That is a dependency the build found in a
  shared prefix, pack-all's, and never declared: ffmpeg-lgpl 7.1.2+cvc.1 linked
  `@rpath/libiconv.2.dylib` on macOS, gettext `libiconv.so.2` on linux/arm64.
  On a BSD, the build environment also puts the host's ports or pkgsrc on the
  search path (`/usr/local`, `/usr/pkg`). So a NEEDED name that only the host's
  packages have fails a native pack too, as OpenBSD ffmpeg-lgpl's ports
  `libiconv.so.7.1` would have; the base system's libraries are fine. A weak
  Mach-O load fails only when the build prefix has the library.
  An ELF RUNPATH/RPATH entry must be absolute or `$ORIGIN`-relative: one that is
  neither (`RIGIN`, `lib`, `/../lib`), or an empty one beside others, is searched
  from the process's current directory and fails the pack on every platform. The
  usual cause is a `-Wl,-rpath,\$ORIGIN` in an autotools recipe's `LDFLAGS`:
  ./configure copies it into the Makefiles, make reads `$O` as an empty variable
  and the library is linked with the RPATH `RIGIN` (libxshmfence and libXext
  shipped it; Linux and FreeBSD packs usually hid it by rewriting `lib/*.so`
  with patchelf, NetBSD has no such pass). In a build that runs through make,
  use `cvc_make_origin_rpath` from `recipes/_common/rewrite-install-paths.sh`
  (it prints `-Wl,-rpath,\$$ORIGIN`; `cvc_make_origin_rpath ../lib .` for two
  entries). Assign its output on a line of its own, so a missing helper stops
  the build, and put the variable in LDFLAGS (see `recipes/libxext/build.sh`).
  Meson, CMake and a direct compiler command take the plain `$ORIGIN`.
  The fix is almost always in the recipe: link the dependency from
  `$CVC_DEPS_PREFIX`, declare it in `depends.runtime`, and do not let an
  optional feature pick up whatever the build host or prefix has installed
  (see `recipes/boost/build.sh`). For a library at a fixed system location the
  bundle cannot carry, list its prefix under **`package.linkage_allow`**; for
  one the consumer supplies, list the value the gate reports
  (`@rpath/libvulkan.1.dylib`, `libX11.so.6`) or a prefix of it. Neither ever
  excuses a build-machine path.
- **`package.baked_path_allow`** — files whose compiled-in build paths were
  reviewed as harmless, as `{path: <glob>, reason: <why>}` entries. The pack
  gate (`check_baked_paths`, `src/cvcpkg/baked_paths.py`) fails a bundle when
  a staged file holds one of the build's directories (install dir, deps
  prefix, work dir, TMPDIR) or any cvcpkg scratch dir (`/tmp/cvcpkg-builder/`,
  `cvcpkg-job-*`) as a string. That is what `--prefix=$CVC_INSTALL_DIR` does to
  every sysconfdir, datadir, libexecdir and plugin dir a program compiles in:
  openssh 10.4.1+cvc.1 read `ssh_config` from, and sshd ran `sshd-session` out
  of, the job's `/tmp/cvcpkg-builder/.../install`, which any local user can
  create. Debug info, symbol tables, `.dynstr`, a PE's PDB path and
  compiled-in source file names (`__FILE__`, a `.pyc`'s `co_filename`) are
  exempt, and so is pip's `direct_url.json`. Fix the recipe for anything a
  program opens: config and state in a system directory
  (`--sysconfdir=/etc`, `--localstatedir=/var`, installed through DESTDIR as
  `recipes/libpq` does), data and modules found relative to the binary
  (`recipes/openssl`'s `modules-dir-beside-libcrypto.patch`). Only a path that
  is never opened belongs in the allow-list.
- **`package.keep_unmodified`** — globs, relative to the install tree, for
  vendor binaries that the post-build relocation passes must not edit: no
  RPATH/RUNPATH, NEEDED or install-name rewrite, no ad hoc re-signing. A glob
  naming a directory keeps its whole tree, and one that matches nothing fails
  the build. Mozilla's Linux Firefox libraries are the example
  (`recipes/firefox-esr`): they apply their own packed relocations from
  dynamic tags patchelf does not know, and once the `$ORIGIN` pass had grown
  libxul.so, Firefox exited without a word. Only use it for a tree that already
  finds its own libraries; the pack-time gate still checks it.
- **`redistributable: false`** — for a vendor payload whose license forbids
  publishing the built tree. The NVIDIA CUDA toolkit is the example
  (`recipes/cuda-toolkit`): its EULA lets a developer ship a few runtime
  libraries inside an application, never nvcc or the SDK as a stand-alone
  product. Such a recipe is built only on the machine that installs it:
  `cvcpkg install <name>` builds it from the recipe (no `--fallback-to-source`
  needed), after putting its `depends.build` and runtime deps in the prefix
  (firefox-esr's geckodriver, used only by its test), its build script
  downloads the payload from the vendor and checks pinned sha256s, and
  nothing is ever published. Every path that would make a
  bundle or a fleet job refuses it: `cvcpkg pack` (before building), `pack
  --from-prefix`, `pack-all` (builds it, does not pack it), build-all's
  `--server-cache-push`, `builds submit-dag` (skips it, and never auto-adds it
  as a dependency), and the server's `/v1/publish`, `/v1/builds` and
  `/v1/builds/dag`. The recipe itself (urls and checksums, no vendor bits) is
  still pushed and browsable. A fleet-built recipe may depend on one: the
  builder agent builds it into that job's dependency prefix from its recipe,
  after the catalog dependencies are installed. It has no installed manifest
  there, so the pack-time reach pass counts every library in the prefix as
  shipped for that job (its documented fallback), and a bundle that links a
  non-redistributable library dynamically relies on the consumer's prefix
  holding it -- which `cvcpkg install` arranges.
- **`license_acceptance:`** — for a vendor payload that may only be downloaded
  once the user accepts the vendor's terms. `recipes/msvc` is the example: it
  lays out Microsoft's compiler and Windows SDK from Microsoft's own packages,
  under the Visual Studio Build Tools and Windows SDK licenses.

  ```yaml
  redistributable: false
  license_acceptance:
    title: "the Microsoft Visual Studio Build Tools and Windows SDK licenses"
    urls:
      - https://go.microsoft.com/fwlink/?LinkId=2179911
      - https://aka.ms/WinSDKLicenseURL
    env: CVCPKG_ACCEPT_MSVC_LICENSE
  ```

  Before `cvcpkg install` (or `install-deps`) builds such a recipe it shows the
  URLs and asks on a terminal. Without a terminal it refuses unless the user
  passed `--accept-license <name>` or set `<env>=1`; cvcpkg never accepts on
  the user's behalf. On acceptance it exports `<env>=1` to the build script,
  which should check it as well, so `cvcpkg build <name>` stays behind the same
  gate. CI accepts explicitly: `windows-recipe-check.yml`'s `accept_license`
  input is the dispatcher's own yes. A builder agent that builds such a recipe
  as a job dependency (see above) gets no prompt: the build script refuses
  unless the builder's own environment sets `<env>=1`.
- **Licence texts** — every bundle carries its upstream licence texts in
  `share/licenses/<name>/`, without the recipe doing anything. After the build
  script runs, cvcpkg copies every top-level `LICENSE*`, `LICENCE*`,
  `COPYING*`, `COPYRIGHT*`, `NOTICE*` and `UNLICENSE` file of the source tree
  there (gmp's `COPYING`, `COPYING.LESSERv3`, `COPYINGv2`; Boost's
  `LICENSE_1_0.txt`), plus a REUSE-style `LICENSES/` directory, and the build
  log names what it took. Two cases need the recipe:
  - the texts are not at the top of the tree: list them, relative to the
    source root, in **`package.license_files`**. Globs are allowed, and an
    entry that matches nothing fails the build:

    ```yaml
    package:
      files: [lib/, include/]
      license_files: [docs/LICENSE.TXT, docs/FTL.TXT, docs/GPLv2.TXT]
    ```
  - the recipe installs `share/licenses/<name>/` itself (eigen, pegtl): cvcpkg
    then leaves that directory alone.

  A build that finds nothing says so with a `WARNING` line. The texts are what
  lets anyone redistribute the bundle: an application that ships the
  libraries, as F2Dock's packages do, copies `share/licenses/` along with them.
  Like any change to a bundle's contents, adding or fixing them reaches
  consumers only with a `cvc_revision` bump.
- **Python packages** are a special case: they use the `python_wheel` /
  `python_sdist` source types plus a `python:` block naming the target
  interpreter and ABI, and every Python package is published as a matrix of
  per-interpreter column recipes (`-cp311`, `-cp312`, `-cp313`, `-cp313t`).
  See [python-wheels.md](python-wheels.md) before authoring one.

### Cross-compilation host tools

Two kinds of build-time tooling exist, and they are treated differently:

- **`depends.host_tools`** — tools that must be on `PATH` during *this*
  recipe's build (e.g. `cmake`, `ninja`). They are resolved and made
  available for the build but are not part of the recipe's own output.
  On a cross build they are resolved for the **build machine**, even when
  the tool also builds for the target: the fleet builder installs them
  into `CVC_HOST_PREFIX` (a cross toolchain such as `emsdk` excepted; it
  installs as a toolchain), so `python312` there is a native interpreter,
  not the target's wasm bundle.
- **`cross_toolchain`** — declared by a recipe that *is itself* a cross
  toolchain (e.g. `emsdk`, a bazel-based toolchain). It lists the target
  platforms it enables and any env vars to export into dependent builds:

  ```yaml
  cross_toolchain:
    target_platforms: [wasm]        # targets this toolchain enables
    env:
      CVC_BAZEL_BIN: "${PREFIX}/bin/bazel"   # ${PREFIX} = the build prefix
  ```

A recipe with a `cross_toolchain` block is a **host tool**: its bundle
manifest carries `bundle.host_tool: true`, and when it is auto-pulled to
cross-build another package it installs into the **separate build prefix**,
never into the deliverable `--prefix`.  More generally, **placement follows the
dependency edge** — `depends.build`/`depends.host_tools` land in the build
prefix (stripped on install unless `--keep-build-prefix`), `depends.runtime`
lands in the install prefix and ships.  File deps accordingly: a build-only tool
under `runtime` will now wrongly ship, and a linked library under `build` will
wrongly not ship.  See
[Build-time deps stay out of the deliverable](cvcpkg-builder-wsl-windows-cross.md#build-time-deps-stay-out-of-the-deliverable)
in the cross-build guide for the `--build-prefix` / `--keep-build-prefix`
CLI semantics and the `share/libcvc-deps/host-tools.yaml` record, and
[source recipes](source-recipes.md) for source packages.

## Build scripts

Build scripts run with these environment variables set:

| Variable | Meaning |
|----------|---------|
| `CVC_SOURCE_DIR` | Extracted upstream source tree. |
| `CVC_BUILD_DIR` | Out-of-tree build directory. |
| `CVC_INSTALL_DIR` | Where to install (the staged prefix). |
| `CVC_DEPS_PREFIX` | Install prefix — this recipe's **runtime** deps (headers/libs you link). |
| `CVC_BUILD_PREFIX` | Build prefix — the **build** closure: host tools on `PATH`, staged source packages at `src/<name>`. |
| `CVC_HOST_PREFIX` | Cross builds only: this recipe's `depends.host_tools` built for the **build machine** (a native `python3.12` beside the target's wasm `python312`), with the runtime deps they run with. Its `bin/` comes first on `PATH`. Unset on native builds. |
| `CVC_JOBS` | Parallelism (`-j`). |
| `CVC_PLATFORM` | `linux`, `macos`, `windows`, a BSD, `wasm`, … |

A minimal CMake `build.sh` is just:

```bash
#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

cvc_cmake_build -DMYLIB_BUILD_TESTS=OFF     # extra -D flags as needed
```

`cvc_cmake_build` (bash) and `Invoke-CvcCMakeBuild` (PowerShell) configure,
build, and install with the right prefix and dependency paths. The env scripts
also export `CMAKE_PREFIX_PATH` as an environment variable, which CMake reads
like `PATH`: on Linux it holds `CVC_DEPS_PREFIX` and `CVC_BUILD_PREFIX`
`:`-separated (`;` on Windows). In a `build.sh`, prepend to it with `:`. To pass it on as a
CMake list instead, write `-DCMAKE_PREFIX_PATH="${CMAKE_PREFIX_PATH//:/;}"`. Meson and
Autotools scaffolds call `meson`/`./configure` directly against the
`CVC_*` variables — see the scaffolded `build.sh` for the exact commands.

## Test, validate, publish

```bash
# Validate the recipe against the schema + check referenced scripts exist
python packaging/validate.py recipes/mylib

# Build it locally
cvcpkg build mylib --recipes-dir recipes --prefix /tmp/mylib-prefix

# Publish the recipe to a server (maintainers)
cvcpkg recipe push mylib --server "$CVCPKG_SERVER_URL" --token "$CVCPKG_TOKEN"
```

Once a recipe is on the server, the builder fleet can build it for every
platform and publish the resulting bundles to the catalog.

Pushed recipes are also **browsable**. The server's package page
(`/package/<name>`) shows the recipe: the yaml, its build scripts and
patches. The same content is served over the API — `GET /v1/recipe/{name}`
returns the raw `recipe.yaml`, with `…/files` (list every artifact),
`…/file?path=…` (fetch one) and `…/archive` (tar.gz or zip) companions;
scope organization recipes with `?org=<org>`. The archive extracts into a
well-formed recipe directory — `<name>/` plus the shared `_common/` helpers
its scripts source — so it is directly usable with
`cvcpkg build <name> --recipes-dir <dir>`. See
[api-reference.md](api-reference.md).
