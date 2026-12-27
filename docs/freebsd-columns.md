# FreeBSD columns: `freebsd` (14.x) and `freebsd15`

FreeBSD keeps one binary ABI per major release, so cvcpkg publishes one column per major:

| Catalog key | Built on | Runs on |
|---|---|---|
| `freebsd` | FreeBSD 14.x (the fleet's `freebsd-build` builders) | FreeBSD 14.x; 15.x only with the compat14x package |
| `freebsd15` | FreeBSD 15.x | FreeBSD 15.x (and OPNsense 26.7, which is FreeBSD 15.1) |

## Why two columns

A program built on 14.x links base's `libutil.so.9`. FreeBSD 15 replaced it with `libutil.so.10`,
so on a stock 15.x host, such as OPNsense 26.7, the 14.x python313 doesn't start:

```
ld-elf.so.1: Shared object "libutil.so.9" not found, required by "python3.13"
```

A program built on 15.x doesn't start on 14.x at all. One `freebsd` key for both would make whichever
builder picked a job decide which hosts can run the result. That's the problem glibc.py solves for
Linux. The keys follow the `wasm`/`wasm-mt` and `windows`/`windows-gnu` precedent: one OS, two ABIs,
two catalog keys. So they come apart everywhere a platform already does:
- the catalog row's identity, archive names and 409s;
- the build cache key;
- builder routing (a job's platform must equal the builder's);
- `cvcpkg install --platform`.

`freebsd` stays the 14.x column. Every FreeBSD bundle published before `freebsd15` existed was built
on 14.x, and so is everything the 14.x builders keep publishing.

## Recipes

Recipes don't change. `platform_family("freebsd15")` is `freebsd`, so for a `freebsd15` build:

- **The matrix:** a recipe's `platform: freebsd` entry is used when it has no `platform: freebsd15`
  entry of its own. An own entry wins, and `any` stays the last fallback.
- **Scopes:** `platforms: [freebsd]` on a dependency or a `package.files` entry covers `freebsd15`.
- **`CVC_PLATFORM` is `freebsd`**, so `case "$CVC_PLATFORM" in freebsd)` in a build script covers both
  columns. `CVC_CATALOG_PLATFORM` is the column itself (`freebsd` or `freebsd15`), for a script that
  must tell them apart.
- **The builder's FreeBSD handling** applies to both: ldconfig hints, the `$ORIGIN` RPATH pass, the
  self-hosted patchelf, and linkage's system library directories.

## Hosts

`detect_platform()` reports a FreeBSD host's column:
- **The major comes from** `freebsd-version -u`, the userland, which is what a binary links against
  (a 14.x jail on a 15.x kernel is a 14.x host). It falls back to the kernel release.
  `CVCPKG_HOST_FREEBSD=15` (or `15.1`) overrides it, as `CVCPKG_HOST_GLIBC` does for glibc.
- **14.x and older are `freebsd`, 15.x is `freebsd15`.** A newer major with no column yet reports
  `freebsd16` and so on. That isn't canonical, so the server refuses such bundles rather than filing
  them under an ABI they don't have.
- **DragonFly BSD stays on `freebsd`**, in compat mode, as before.

So a builder on FreeBSD 15.x registers as `freebsd15` and only takes `freebsd15` jobs, and
`cvcpkg install` on a 15.x host resolves `freebsd15` rows. A cross-install names the column:
`cvcpkg install python313 --platform freebsd15 --arch x86_64 --prefix ./fbsd15`.

## The pack-time check

Every FreeBSD-built ELF object carries an `NT_FREEBSD_ABI_TAG` note, with the `__FreeBSD_version` it
was linked against: 1404000 for 14.4, 1501000 for 15.1. `cvcpkg.freebsd.check_column` reads it from
every object in the install tree, and packing fails if any object belongs to another column:
- `freebsd15` takes 15.x objects only;
- `freebsd` takes 14.x or older.

This is the FreeBSD counterpart of the glibc floor check. It catches a job that ran on the wrong
builder, or `cvcpkg pack --platform freebsd15` run on a 14.x host. Objects with no tag pass: scripts,
data, Python sources.

## Publishing a `freebsd15` column

1. A FreeBSD 15.x builder running this cvcpkg (it registers as `freebsd15`).
2. `populate-server` with `platforms=freebsd15` and the recipes to build, or
   `cvcpkg builds submit-dag --platform freebsd15 ...`.

The server must be deployed with this change before either: it refuses a platform outside
`CANONICAL_PLATFORMS` with a 422.
