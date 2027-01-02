# OPNsense sources as cvcpkg packages

`opnsense-nano` is Deciso's OPNsense 26.7 nano image, byte for byte. `opnsense-image` is
the same image as a bootable qcow2. This document covers the third piece, which an audit
of either needs: every source the image was built from, as cvcpkg packages.

```sh
cvcpkg install opnsense-sources --prefix ./opnsense-26.7-sources
```

That installs 727 source packages: 3.73 GiB of upstream files plus the OPNsense
repositories. Each package lands at `src/<name>/`.

## What there is

| Package | What it holds |
|---|---|
| `opnsense-core-src`, `opnsense-src-src`, `opnsense-ports-src`, `opnsense-plugins-src`, `opnsense-tools-src` | The OPNsense project's own repositories, each at its `26.7` tag's commit (GitHub's archive of that commit, unpacked). `src` is OPNsense's FreeBSD 15.1 base and kernel. `ports` holds every port's Makefile, `distinfo` and patches. `tools` is the build system. |
| `opnsense-<port>-src` (722 packages) | The upstream source files ("distfiles") of one port, exactly as published: not unpacked, and each checked against the sha256 and size in the port's `distinfo`. Ports that build from the same files share one package, named after the port whose `distinfo` lists them; for example, `opnsense-php85-src` covers `lang/php85` and every `php85-*` extension. |
| `opnsense-sources` | A meta-package whose run-time dependencies are all of the above, each pinned to its version. |

The set covers the image's 168 package origins plus everything needed to build them:
761 ports in all, 592 of them build-only. The 26.7 image's package list was read from
its own pkg database (169 packages). Those 168 origins exclude `opnsense/opnsense`, which
is core and built from `opnsense-core-src`.

Each `opnsense-<port>-src` installs its files and three records beside them:
- `distfiles.tsv`: path, sha256, size and URLs;
- `PROVENANCE.md`: which ports build from the files, which packages they make, and
  whether those are in the image;
- `FETCHED.tsv`: where each file actually came from when the package was built.

Names are prefixed `opnsense-` so nothing outside this set resolves to them. cvcpkg's own
`openssl-src`, `bzip2-src` and the rest stay separate, at their own versions.

## How the inventory was made

Everything is regenerated from `tools/opnsense/inventory-26.7.json`. To make it:

1. **The image's packages.** Boot the nano image at first boot. At the config
   importer's device prompt, `!` gives a root shell without a login (see
   `src/sbin/opnsense-importer` in opnsense/core). There, run
   `pkg query '%o|%n|%v|%L|%sb|%R'`.
2. **The build's view.** On a FreeBSD 15.1 VM:
   - clone opnsense/tools and check out its `26.7` tag;
   - `make update-core,plugins,ports,src VERSION=26.7`, which puts all four
     repositories at their `26.7` commits;
   - run `tools/opnsense/collect-inventory.sh`.

   That script fills tools' `config/26.7/make.conf` with `build.conf`'s product versions
   (PHP 8.5, Python 3.13, OpenSSL 3.5, Perl 5.42, …). For every origin and everything it
   depends on (`all-depends-list`), it then records `PKGNAME`, `PORTVERSION`, `LICENSE`,
   `WWW`, the `distinfo` file and `fetch-urlall-list`.
3. **The inventory.** `tools/opnsense/build_inventory.py` combines the two with the five
   repository archives' sha256 into the inventory JSON.
4. **The recipes.** Run `tools/opnsense_source_packages.py --inventory
   tools/opnsense/inventory-26.7.json`. It writes the recipes; `--check` reports drift
   without writing anything.

A file listed in a port's `distinfo` but not fetched for amd64 with these options is left
out, and listed under `not_fetched_for_amd64`. These are Rust's bootstrap compilers for
other architectures, plus documentation tarballs that are switched off here (35 entries).

## What the inventory found (checked 2026-12-22)

Every one of the 2,685 files was fetched and matched its pin, but not all of them came
back from upstream as published:

- **GitHub commit patches have drifted.** The five patches `ports-mgmt/pkg` applies from
  `github.com/opnsense/pkg/commit/<sha>.patch` no longer match their `distinfo`. GitHub
  now abbreviates the blob hashes on each patch's `index` lines to 10 characters, where
  they were 9 when the port was updated. Git lengthens its abbreviations as a repository
  grows. Re-abbreviating to 9 gives the pinned sha256 exactly.
  `recipes/_common/opnsense-distfiles.sh` makes that repair, keeps the file only if its
  sha256 and size then match, and records it in `FETCHED.tsv`.
- **A release tag was moved after the release.** opnsense/update's `26.7` tag pointed at
  `fca044c867d8eeedbb08edd1e5cf6eae1a080976` when the image was built (tagged
  2026-07-13 10:28Z). It was deleted and re-created on 2026-07-17 at
  `2df9dd9eee8a30c5ee8b3f5b7f2f9f8525dabe25` (an amended "README: ready for 26.7"). So
  GitHub's archive of the tag is no longer the file the port pins. GitHub's repository
  activity log shows the move. The old commit is still fetchable by its SHA, and
  regenerating its archive the way GitHub does reproduces the pinned file exactly:

  ```sh
  git archive --format=tar --prefix=update-26.7/ fca044c8… | gzip -n
  ```

  The recipe's first source is that regeneration (a `git-archive:` URL); it is used only
  if the sha256 matches. The image's opnsense-update is therefore `fca044c8`, not what
  the tag names today.
- **The Rust toolchain is bootstrapped from a binary.** `lang/rust` (build-only: it
  builds the Rust parts of the image's packages) builds from source using the Rust
  project's own `rustc`/`cargo` 1.95.0 FreeBSD binaries. Those binaries are among the
  distfiles here, but an audit that needs the toolchain built from source all the way
  down has to bootstrap it separately.

## For the next release

Run steps 1–4 above at the new tag. The repositories' archives need new sha256s (fetch
GitHub's archive of each tag's commit). Then commit the new inventory beside the old one:
the recipes of one release stay buildable while the next one's are added.
