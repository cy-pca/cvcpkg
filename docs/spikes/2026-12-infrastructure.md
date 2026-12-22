# Spike: is cvcpkg fit to deliver KTI's infrastructure tooling? (December 2026)

**Verdict: fit with gaps.** For KTI's NetBox practice pilot (Ubuntu 24.04 hosts and VMs, x86-64-v2), cvcpkg
can deliver the tools today: pinned versions, hash-checked downloads, per-project prefixes, upgrade and
roll-back, and installs from a local mirror with no internet, including from cloud-init and into OCI
images. It is **not yet fit** for three things KTI will need beyond the pilot:

1. **Rocky 9 / RHEL 9 hosts.** The cvcpkg CLI itself and every bundle cvcpkg compiles need glibc 2.35, and
   Rocky 9 has 2.34. The upstream Go tools run there; cvcpkg cannot install them.
2. **Signed artifacts.** Ed25519 signing exists and works in a test, but publish never sends a signature.
   Not one of cvcpkg.org's 21,403 catalog rows is signed, and the catalog itself is unsigned.
3. **Locked installs.** `install` re-resolves against the catalog every time. A committed lockfile can
   be replayed with `cvcpkg sync`, but there is no `--locked` mode, and the README describes one that
   does not exist.

Everything below was tested on prettyhatemachine (Ubuntu 24.04, 2x Xeon E5-2650 v2 Ivy Bridge, x86-64-v2,
no AVX2; Incus 7.8; Docker 29.9) with the cvcpkg 2.5.20 CLI, on 2026-12-21. Nothing was installed
system-wide; scratch prefixes, a scratch Incus project (`cvcpkg-spike`) and a network namespace were
used. Supporting files are in [`2026-12-infrastructure/`](2026-12-infrastructure/).

## Contents

- [Summary by question](#summary-by-question)
- [1. Single-binary infrastructure tools](#1-single-binary-infrastructure-tools)
- [2. Python and other-language tools](#2-python-and-other-language-tools)
- [3. Reproducibility and supply chain](#3-reproducibility-and-supply-chain)
- [4. Offline and air-gapped installs](#4-offline-and-air-gapped-installs)
- [5. Targets](#5-targets)
- [6. Use inside the infrastructure](#6-use-inside-the-infrastructure)
- [7. Alternatives](#7-alternatives)
- [Gaps, with rough effort](#gaps-with-rough-effort)
- [Recommendation for KTI's NetBox pilot](#recommendation-for-ktis-netbox-pilot)
- [What was not tested](#what-was-not-tested)

## Summary by question

| # | Question | Result |
|---|----------|--------|
| 1 | Package and pin single-binary tools; upgrade, roll back, side by side | **Yes.** 5 recipes built and tested (OpenTofu + Incus provider, Prometheus/promtool, node_exporter, gnmic). Exact pins, upgrade and pin-back work offline. Side by side means separate prefixes, not two versions in one. |
| 2 | Python and other languages | **Python yes** (#691, merged, for the importer; ANTA needs 8 pure-Python recipes, all compiled deps exist). **Ruby no**: no interpreter or gem model, so Oxidized should stay a container. |
| 3 | Reproducibility and supply chain | **Partial.** Download hashes enforced end to end; rebuilds give identical payloads (only `built_at` differs). No signatures in practice, no `--locked`, no provenance beyond who/when/recipe hash. Audit log is hash-chained. |
| 4 | Offline / air-gapped | **Yes, with a hand-made catalog.** File catalog in a no-network namespace, and an HTTP site mirror on an isolated Incus bridge, both work. No command builds the mirror; a 50-line script did. |
| 5 | Targets | **x86-64-v2, Ubuntu 22.04/24.04: yes. Rocky 9: no** (CLI and compiled bundles need glibc 2.35). **arm64**: recipes' arm64 paths pass under qemu; no arm64 CLI in the GitHub release. No install-time glibc or CPU-level check. |
| 6 | cloud-init, OCI, config bundles | **cloud-init yes** (3 containers + 1 VM). **OCI: feeds images, does not build them** (multi-stage `FROM scratch` works offline). **Config bundles: possible, keep them in Git.** |
| 7 | Alternatives | cvcpkg is the only option here that does per-project prefixes, offline mirrors and Python/native stacks on one model; apt repos and container registries have the stronger signing story today. |

## 1. Single-binary infrastructure tools

**Recipes added** (this PR), each repackaging upstream's release binary unchanged, linux x86_64 and arm64:

| Recipe | Version | Upstream integrity | Test (`test.sh`) |
|--------|---------|--------------------|------------------|
| `opentofu` | 1.13.12 | SHA256SUMS; cosign (.sig/.pem) and GPG per archive | `tofu version`; init + validate + apply + destroy of a `terraform_data` config with the registry forbidden |
| `terraform-provider-incus` | 1.2.1 | GPG-signed SHA256SUMS | `tofu init` from the package's filesystem mirror only; lock file pins 1.2.1; `zh:` hash enforcement (below); provider schema validates and rejects a misspelt argument |
| `prometheus` | 3.17.0 (prometheus + promtool) | sha256sums.txt, unsigned | `promtool check config/rules`, `promtool test rules`, a broken rule rejected; prometheus serves `/-/ready` and scrapes itself (`up == 1`) |
| `node-exporter` | 1.13.1 | sha256sums.txt, unsigned | serves `/metrics` with `node_exporter_build_info{version="1.13.1"}` and host metrics |
| `gnmic` | 0.50.0 | checksums.txt, unsigned | `gnmic path` from a YANG module; a capabilities request to a closed port fails cleanly |

All five are static Go binaries, `CGO_ENABLED=0`, `GOAMD64=v1` (read with `go version -m` using cvcpkg's own
`go` package), so they run on any x86-64 and any glibc.

**Pinning by exact version and hash.** The chain is:

1. upstream's checksum file;
2. `source.artifacts.<os>-<arch>.sha256` in `recipe.yaml`, checked by the new
   `recipes/_common/prebuilt-fetch.sh`, which reads the recipe's own `source:` block, so the yaml is the
   enforced copy (in `go` and `geckodriver` the yaml values are documentation and the scripts carry their
   own copies);
3. the bundle's sha256 in the catalog;
4. checked on every download and cache hit by the client (`installer.py`, `cache.py`).

Every packed binary is byte-identical to upstream's (`cmp` against a fresh extract), so anyone can check a
bundle against upstream's checksums.

`cvcpkg install opentofu==1.13.11+cvc.1` pins an exact version; `name==version` is the only pin syntax.

**Upgrade and roll back** (offline, in a network namespace, from a file catalog holding opentofu 1.13.11 and
1.13.12; [`offline-install-tests.sh`](2026-12-infrastructure/offline-install-tests.sh)):

```
install opentofu==1.13.11+cvc.1  -> OpenTofu v1.13.11
upgrade opentofu                 -> "opentofu: 1.13.11+cvc.1 -> 1.13.12+cvc.1", OpenTofu v1.13.12
install opentofu==1.13.11+cvc.1  -> OpenTofu v1.13.11, lockfile back to 1.13.11+cvc.1
```

There is no `rollback` or `downgrade` command; installing the old pin is the roll-back, and it works.

**Side by side.** Two prefixes held 1.13.11 and 1.13.12 at once. One prefix holds one version of a name:
the lockfile is keyed by name and a new install replaces the entry (`lockfile.py`). A per-project prefix
(`--prefix`, default `./deps`) is the unit of isolation, which suits per-project tool pinning.

**OpenTofu providers offline.** `terraform-provider-incus` installs upstream's zip unchanged in OpenTofu's
packed mirror layout, `share/opentofu/plugins/registry.opentofu.org/lxc/incus/terraform-provider-incus_1.2.1_linux_amd64.zip`.
With a `filesystem_mirror` CLI configuration and no registry, `tofu init` installs it. Two findings:

- A mirror install records only an `h1:` hash and says "(unauthenticated)".
- A committed `.terraform.lock.hcl` holding just the `zh:` hash (the zip's sha256, the value in upstream's
  signed SHA256SUMS) is enforced: init from the mirror succeeds against the right `zh:` and fails against a
  wrong one ("doesn't match any of the checksums"). So the lock file is what ties a mirror install to
  upstream's signature. `test.sh` checks both cases.

**Also checked, not packaged:**

- **Grafana Alloy 1.23.0.** `CGO_ENABLED=1`, dynamically linked, needs only `GLIBC_2.14` (fine on Rocky 9).
  It is a 441 MB binary, and the zip drops the exec bit, so a recipe must `chmod`. Upstream ships an SPDX SBOM.
- **containerlab 0.83.0.** Static Go binary, 81 MB. Packaging is trivial, but running labs needs root and
  Docker, which cvcpkg does not provide.

Both recipes would take under an hour with the helper.

## 2. Python and other-language tools

**pynetbox, openpyxl, odfpy:** cy-pca/cvcpkg#691 (merged 2026-12-21 as 6376cf5d; not yet on the
catalog) built and tested the cp311–cp313t columns; not re-tested here.

**ANTA 1.11.0** (requires Python >= 3.11). Its runtime tree, walked from PyPI metadata
(`requires_dist`, no extras), against `recipes/*-cp312`:

- **Already in cvcpkg:** every compiled dependency: cryptography 48.0.0, cffi, pydantic-core 2.46.4,
  markupsafe, pyyaml 6.0.3. Also asyncssh 2.23.1, httpx 0.28.1, jinja2, pydantic 2.13.4, requests 2.34.2
  and click 8.4.1 (for the `cli` extra). All meet ANTA's constraints.
- **Missing, all pure Python:** `anta`, `cvprac`, `pydantic-extra-types`, `pydantic-settings`,
  `python-dotenv`, `rich`, `markdown-it-py`, `mdurl`. These are `SEED_PACKAGES` entries for
  `tools/gen_python_recipes.py`, the way #691 added pynetbox. Rough effort: half a day to a day with CI.
- **Note:** cvcpkg's columns trail PyPI (cryptography 48.0.0 against 51.0.1 upstream, pydantic 2.13.4
  against 2.14.4). That is fine for ANTA, but security updates to compiled wheels need someone to bump them.

**Oxidized 1.0.0** (Ruby). cvcpkg has no Ruby interpreter and no gem model. Oxidized's gems include three
native extensions: rugged (libgit2), bcrypt_pbkdf and psych (libyaml). cvcpkg has `openssl`, `zlib`,
`libffi`, `readline`, `yaml` and `gmp`, but no libgit2 (only a Rust crate).

Doing Ruby properly means a CRuby recipe plus a per-gem or Gemfile.lock-vendored model like the Python
one: roughly 1–2 weeks. **Recommendation: run Oxidized from its upstream container image pinned by
digest**, not through cvcpkg.

## 3. Reproducibility and supply chain

**Lockfiles.** `install` writes `<prefix>/share/libcvc-deps/lockfile.yaml`: for each bundle `name`,
`version`, `sha256`, `size_bytes` and `archive_url`, plus `catalog_revision`. `catalog_sha256` is always
empty (`_install.py` never passes it), and dependencies are not recorded.

Tested:

- **An unpinned `install` moves a prefix.** In a prefix whose lockfile held opentofu 1.13.11,
  `cvcpkg install opentofu` installed 1.13.12. The lockfile records the prefix; it does not pin it. README
  "Step 4" says to commit `cvcpkg.lock.yaml` and that a re-run replays it. No such file is written or read.
- **`cvcpkg sync` is the working replay.** A lockfile copied into an empty prefix and `cvcpkg sync
  --prefix` restored all 14 bundles at the recorded URLs and sha256s. With the URLs unreachable it
  succeeded from a warm sha256-keyed cache (`$CVCPKG_CACHE/<sha256>/<file>`), and failed cleanly with an
  empty one ([`offline-lockfile-signature-tests.sh`](2026-12-infrastructure/offline-lockfile-signature-tests.sh)).
  That is a usable "install from lockfile" today, though it is not documented as one.

**Source and artifact hashes.**

- **Bundle archives:** sha256 checked on every download and cache hit.
- **Recipe sources:**
  - `tarball`: checked only when `sha256` is set; the schema does not require it.
  - `python_wheel` / `python_sdist`: required and checked.
  - `git`: pinned to a commit.
  - `prebuilt`: never fetched by cvcpkg core. The build script must fetch and check it, which the new
    helper does from the yaml. `recipes/bazel` lists prebuilt files with no sha256 at all.

**Signatures.** cvcpkg has Ed25519 signing (`cvcpkg key`, `cvcpkg sign`, `pack --signing-key`,
`install --verify-signatures` / `--require-signatures`). With a scratch key and a hand-built catalog row:

| Case | Result |
|------|--------|
| `--require-signatures`, signed bundle, key in keyring | `signature verified for opentofu (key: kti-spike)` |
| `--require-signatures`, unsigned bundle | refused: "has no signature, but --require-signatures was requested" |
| `--require-signatures`, one character of the signature changed | refused: "Signature invalid ... did not verify" |
| `--require-signatures`, key not in keyring | refused: "No trusted keys in keyring" |
| default install, tampered signature | **installed**; verification is off by default |

The client works; the pipeline doesn't. `cvcpkg publish` drops `.sig` files and never sends a signature
(`cli/_publish.py`), and `/v1/publish` would store one unverified. cvcpkg.org's catalog has **0 signed rows
of 21,403**, and the catalog is not signed either. There is no TUF, sigstore, in-toto or SLSA; signing by
default is an open roadmap item (CVCPKG-ROADMAP 1.5).

All 21,403 rows also carry an `http://cvcpkg.org/...` `archive_url`. The server builds it from the request
behind Apache, and Apache redirects to https. Integrity holds, because the sha256 comes from the https
catalog, but lockfiles record http URLs and the first hop of every download is plaintext.

**Proving a rebuild identical.** Each recipe was packed twice from the same inputs.

- **Archives differ.** `manifest.yaml` embeds `built_at` (twice); nothing else changed.
- **Payloads are identical.** The sha256 of every file except the manifest matched across runs for all
  five, and tar members are normalised (mtime 0, uid/gid 0, sorted).

So a rebuild check today is "unpack both, hash everything but `share/libcvc-deps/*/manifest.yaml`". A
`SOURCE_DATE_EPOCH`-style fixed `built_at` would make the archives byte-identical (gap 7). There is no
`verify --rebuild` command.

**Provenance and who can publish.**

- **What is recorded:**
  - catalog row: `published_by` (token or user), `published_at`, `recipe_version` (a transitive
    `recipe_sha256` of the recipe and its dependencies' recipes);
  - bundle manifest: builder hostname, OS and arch.
- **What is not:** the recipe's git commit, the builder job, the build log.
- **Who can publish:** a token with the `publisher` or `admin` role, and membership for an org namespace.
  OIDC is for people (dashboard login, IdP groups to roles); CI has no trusted publishing.
- **Audit trail:**
  - The server's audit log is append-only with a SHA-256 hash chain, and records publish, yank, unyank,
    delete, nuke and token events. `GET /v1/audit` and `/v1/audit/verify` are admin-only.
  - `package.published` and the lifecycle webhooks are HMAC-signed.

**SOC 2 change-management evidence.** Partly, and only with KTI owning the mirror.

- **What cvcpkg gives:**
  - recipes reviewed in pull requests, with CI logs;
  - a catalog row saying who published what, when, from which recipe hash;
  - a tamper-evident server audit log;
  - per-prefix lockfiles listing exact bundles and hashes.
- **What is missing:**
  - signed artifacts;
  - a link from a bundle to the recipe commit and the build job's log;
  - any record of which hosts installed what (lockfiles stay on the host unless KTI commits or collects them).

Whether that satisfies KTI's auditor is KTI's call. The practical setup is a KTI-controlled catalog,
lockfiles committed next to the configuration they serve, and changes made by PR.

## 4. Offline and air-gapped installs

**File catalog, no network at all.** Inside `unshare -rn` (no interfaces; `curl https://cvcpkg.org` fails to
resolve), `cvcpkg install opentofu terraform-provider-incus prometheus node-exporter gnmic python312
--catalog catalog-file.json --prefix ...` installed 14 components and they ran (Python's `ssl` reports
OpenSSL 3.4.1). The catalog's `archive_url`s were `file://` paths. Nothing in install needed the network
(no update check or telemetry call blocked it).

**HTTP site mirror on an isolated network.** The test setup:

- **Network:** Incus bridge `cvcspike0` (10.252.0.1/24), no NAT, default-reject ACLs, with egress allowed
  only to the host's port 8080. Each guest's `curl https://cvcpkg.org` failed.
- **Mirror:** a static directory served by `python3 -m http.server` on 10.252.0.1:8080, holding the cvcpkg
  2.5.20 standalone binary, `catalog.json` and 16 archives (322 MB).
- **Install:** cloud-init in each guest fetched the CLI, checked its sha256, then installed the five tools
  and python312 from `--catalog http://10.252.0.1:8080/catalog.json`
  ([`cloud-init-user-data.yaml`](2026-12-infrastructure/cloud-init-user-data.yaml)).
- **Results:** Ubuntu 22.04 and 24.04 containers and an Ubuntu 24.04 VM succeeded; Rocky 9 failed (see 5).

**What is missing is the tooling to make the mirror.**

- **Downloading is covered.** `cvcpkg download NAMES -o DIR` fetches archives and follows dependencies (9
  archives for `python312`).
- **No command writes a catalog for the downloaded set or rewrites its URLs.** That took
  [`make_catalog.py`](2026-12-infrastructure/make_catalog.py), about 50 lines: rows copied from cvcpkg.org's
  catalog for its archives, rows built from each archive's manifest for local packs, `archive_url`
  rewritten, and signatures attached.
- **A self-hosted server exists but wasn't tested.** `cvcpkg-server --mirror-mode` (read-only mirror) and a
  self-hosted `cvcpkg-server run` would be the heavier routes.
- **Carrying the cache works.** A sha256-keyed `CVCPKG_CACHE` copied to the site, plus a committed lockfile
  and `cvcpkg sync`, restores a prefix without any catalog.

## 5. Targets

| Target | Upstream Go tools (these recipes) | cvcpkg-compiled bundles (python312 + deps) | cvcpkg CLI 2.5.20 |
|--------|-----------------------------------|--------------------------------------------|-------------------|
| x86-64-v2 (this Ivy Bridge, no AVX2) | run (GOAMD64=v1) | run | runs |
| Ubuntu 24.04 (glibc 2.39), container + VM | run | run | runs |
| Ubuntu 22.04 (glibc 2.35), container | run | run | runs |
| **Rocky 9.9 (glibc 2.34)**, container | run (copied in by hand) | **fail**: `libpython3.12.so.1.0: GLIBC_2.35 not found` (`hypot`) | **fails to start**: `[PYI-246:ERROR] Failed to load Python shared library ... GLIBC_2.35 not found` |
| linux arm64 | recipes' arm64 build path run with a `uname` shim and the binaries exercised under `qemu-aarch64-static` (from Ubuntu's archive, extracted to scratch): hashes match, `tofu apply`, `promtool check config`, node_exporter `/metrics` (2,715 series), `gnmic path` | not run; bundles inspected: LOAD segments 64K-aligned (fine on 64K-page Grace kernels), libpython needs GLIBC_2.35 here too | **no linux-arm64 binary** in the GitHub release; cvcpkg.org has a `cvcpkg` 2.5.20 linux/arm64 bundle and `install.sh` maps aarch64 (not tested) |

**Why Rocky 9 breaks.** `src/cvcpkg/glibc.py` sets `DEFAULT_FLOOR = (2, 35)`, Ubuntu 22.04's glibc, and the
fleet builds against it. The PyInstaller CLI bundles the same kind of libpython. glibc 2.35 added a new
`hypot` symbol version, so anything linked against 2.35's libm that calls `hypot` needs 2.35.

**No install-time protection.** The floor is enforced only at pack time and never stored in the catalog.
With `CVCPKG_HOST_GLIBC=2.34`, `cvcpkg install python312` installed all 9 bundles without a warning. The
same holds for CPU levels: `build.min_cpu` (x86-64-v3, used by 4 recipes: Mitsuba and Dr.Jit) routes
builds and "changes nothing for consumers", so a v2 host would install a v3 bundle and fail with SIGILL.
None of the tools KTI needs is affected.

## 6. Use inside the infrastructure

**cloud-init in an Incus VM: yes.** The same user-data worked in an Ubuntu 24.04 VM (`systemd-detect-virt`:
kvm) and in three containers, against the site mirror, with no internet. The pattern is short:

1. fetch the standalone CLI and `sha256sum -c` it;
2. `cvcpkg install name==version ... --catalog <mirror> --prefix /opt/<project>`.

No cvcpkg-specific cloud-init module is needed.

**OCI images: cvcpkg feeds them, it does not build them.** A two-stage Dockerfile built with
`--network=none` ([`Dockerfile.scratch-prefix`](2026-12-infrastructure/Dockerfile.scratch-prefix)):

1. **Install stage:** a digest-pinned `ubuntu:24.04` stage installs prometheus and node-exporter from a
   `file://` catalog in the build context.
2. **Final stage:** `FROM scratch` copies the prefix in. Prometheus and node_exporter ran in the 436 MB
   image, and the lockfile travels in it as an inventory.

There is no `cvcpkg image build-oci`. `cvcpkg image` is for VM disk images ([image-packages.md](../image-packages.md),
`haiku-image`), which is relevant to Incus: a VM image can be a versioned, hash-checked cvcpkg package
today.

**Configuration bundles: possible; keep them in Git.** A scratch `kti-prometheus-rules` recipe (`platform:
any`, `prometheus` as a build dependency) checked and unit-tested its rules with promtool at build time and
packed to `kti-prometheus-rules-2026.12.21+cvc.1-any-noarch-none-none.tar.gz`. A broken expression failed
the pack with promtool's parse error.

It works, but keep KTI's Incus YAML, NetBox configuration and Prometheus rules in Git and validate them in
CI with cvcpkg-delivered `tofu`, `promtool` and `gnmic`, because:

- Git already gives review, diff and history.
- [Recipe ownership](../recipe-authoring.md#recipe-ownership--where-a-recipe-lives) puts such recipes in
  KTI's repository, not here.
- The pilot's rule that nothing derived from customer data leaves the machine means any such package must
  never reach cvcpkg.org, only a local catalog.

Package configuration only for a site that cannot pull from Git, and then as a local-catalog package next
to the tools.

## 7. Alternatives

Only the first and last rows were exercised here (the recipes wrap the first; the OCI test used the last).
The rest is from documentation and experience, not tested in this spike.

| Option | Pinning and integrity | Offline / air-gap | Per-project, no root | Python/native stacks | Fit for KTI |
|--------|----------------------|-------------------|----------------------|----------------------|-------------|
| **Upstream release binaries pinned by hash** (a script plus SHA256SUMS) | exact; checks only what the script checks; upstream signatures if you verify them | copy the files | yes | no | Fine for 3–5 Go tools. Every tool needs its own script, and there is no index, dependency handling or upgrade path. This is what the cvcpkg recipes do inside. |
| **apt repo (aptly / reprepro)** | GPG-signed repository metadata, the strongest signing story of these | mirror or snapshot the repo | **no**: system-wide, root, one version per host | via distro packages or hand-built .debs | Good for fleet-wide host agents (node_exporter as a systemd service). It needs a parallel dnf repo for Rocky, and someone must build the .debs. |
| **Nix** | content-addressed, signed binary caches, reproducible by design | `nix copy` / closures | per-user profiles; `/nix` needs root once | yes, best in class | Technically strongest, but a steep learning curve and a large operational change for a small team. |
| **mise / asdf** | per-project version pins; integrity depends on the backend or plugin (asdf plugins run third-party shell) | downloads from upstream at install time; offline needs a pre-seeded cache | yes | Python via plugins, native libs no | Convenient on developer laptops; weak for air-gapped sites and audit. |
| **Container images** | digest pins; cosign signatures and SBOMs widely available; registry mirroring well understood | local registry | rootless Podman/Docker | yes, inside the image | Right for services: NetBox (netbox-docker), Oxidized, Grafana. Wrong for host agents and CLIs on hosts and VMs. |

cvcpkg sits between upstream binaries and Nix. It gives one index, per-project prefixes, dependency
closures that include compiled Python, offline mirrors, and Linux/macOS/Windows/BSD from one recipe set. It
lacks signing and locked installs (both partly built), and its glibc floor excludes RHEL 9.

## Gaps, with rough effort

Effort is engineering time on cvcpkg, excluding review and fleet rebuild time.

| # | Gap | Why it matters to KTI | Rough effort |
|---|-----|-----------------------|--------------|
| 1 | glibc floor 2.35 excludes Rocky/RHEL 9 (2.34), for the CLI and for compiled bundles | Rocky 9 sites cannot run cvcpkg at all | CLI built on a manylinux_2_28 or Rocky 9 image: 1 day. A ≤2.34 Linux builder lane plus republishing the Python stack: 2–4 days plus fleet time. |
| 2 | glibc floor and CPU level not in catalog rows; install never checks them | silent runtime failures on older hosts | 1–2 days (server migration, publish, client check) |
| 3 | signatures never published; catalog unsigned; verification off by default | no artifact signing for SOC 2 | Publish sends `.sig`, server verifies against org keys, fleet signs: 3–5 days. A signed catalog digest: another 2–3 days. |
| 4 | no `install --locked`; README documents a lockfile replay that does not exist | reproducible installs on new hosts | `install --locked` / `sync --lockfile FILE` with a lockfile outside the prefix: 1–2 days; README fix: minutes |
| 5 | no command to build a mirror (catalog subset + URL rewrite + archives + CLI) | air-gapped sites | 1–2 days (`make_catalog.py` is the prototype) |
| 6 | `prebuilt` payloads not fetched or verified by core; `tarball` sha256 optional | an unverified download can ship | Core fetches `source.artifacts[<os>-<arch>]` and requires sha256 for tarball/prebuilt: 1 day, plus fixing recipes with no hash (bazel) |
| 7 | `built_at` in the manifest makes rebuilt archives differ | proving rebuilds identical | Fixed or source-derived `built_at`, plus `cvcpkg verify --rebuild`: 1–2 days |
| 8 | provenance lacks recipe commit, builder job and log link | change-management evidence | Fields on publish and in the row: 1–2 days; SLSA/in-toto attestations: more |
| 9 | `archive_url` is http:// on cvcpkg.org | plaintext first hop; lockfiles record http | Honour `X-Forwarded-Proto` behind Apache: half a day |
| 10 | no linux-arm64 standalone CLI in the GitHub release | Grace / GB300 hosts | half a day to a day (arm64 runner in the release workflow) |
| 11 | ANTA recipes | Arista testing | half a day to a day |
| 12 | Ruby interpreter + gem model (Oxidized) | config backups | 1–2 weeks; not recommended (use the container) |

## Recommendation for KTI's NetBox pilot

1. **Use cvcpkg for the pilot's tools now, from a local catalog on prettyhatemachine.**
   - The importer's Python stack once #691 is published.
   - `promtool`, `gnmic` and `node_exporter` for the monitoring drills, and OpenTofu with the Incus provider
     if Phase 2 moves the Incus YAML to OpenTofu.
   - Generic tools carry no customer data, so they may come from cvcpkg.org once published.
   - KTI-specific recipes (configuration, importer packaging) stay in `kti-engagement` and go only into a
     local catalog, never cvcpkg.org.
2. **Pin and record.**
   - Install with `name==version` only.
   - Commit each prefix's `lockfile.yaml` in `kti-engagement` and restore with `cvcpkg sync`.
   - For OpenTofu, also commit `.terraform.lock.hcl` with the providers' `zh:` hashes.
3. **Keep configuration in Git** and validate it in CI with the cvcpkg-delivered tools; do not package it
   for the pilot.
4. **Run services as containers pinned by digest:** NetBox (netbox-docker 5.1.2, as planned), Oxidized if
   it is used, Grafana.
5. **Do not plan on cvcpkg for Rocky 9 / RHEL 9 sites or for signed-artifact evidence** until gaps 1 and 3
   are closed. For a Rocky 9 site before then, the upstream Go tools can be shipped as files: they run there.
6. **Smallest useful next steps in cvcpkg, in order:** gap 4 (README fix, then `--locked`), gap 9, gap 1
   (CLI first), gap 5, gap 3.

## What was not tested

- Any build on a real arm64 machine, a Grace or GB300 host, or a 64K-page kernel; only qemu-user and
  ELF inspection.
- Most of the fleet path. On the PR's first dev-fleet build (`build-on-dev`, DAG `pr-692-50954418064-1`),
  opentofu, terraform-provider-incus, prometheus and node-exporter built, tested and packed on a linux/x86_64
  dev builder. gnmic (job #25822) failed, and its log was not reachable from prettyhatemachine. A likely
  cause, `gnmic version | head -1` under `pipefail` (1 SIGPIPE failure in 300 local runs), is fixed in the
  PR; the rerun is the check. Publishing and the macOS/Windows columns were not tested (the recipes are
  linux-only).
- `cvcpkg-server --mirror-mode` and a self-hosted server as the site mirror; `install.sh` on arm64.
- `pip install` of cvcpkg on Rocky 9 (cvcpkg is not on PyPI; a source checkout needs Python >= 3.10).
- Upstream signatures: OpenTofu's cosign/GPG and the Incus provider's GPG were not verified here, only the
  checksum files.
- Alloy and containerlab beyond linkage and `--version`.
- Nix, mise/asdf and apt repos (table above is not from tests).
