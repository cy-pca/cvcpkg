# opnsense-re2c-src: provenance

The upstream source files of `devel/re2c` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/re2c) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `re2c-4.5.1.tar.xz` | `ffea067c11aa668bcb42885be6e6cd000302000b7747d2bb213299ec66b7864e` | 1,926,044 |

Ports built from these files: `devel/re2c`.

Packages: re2c 4.5.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
