# opnsense-catch-src: provenance

The upstream source files of `devel/catch` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/catch) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `catchorg-Catch2-v2.13.10_GH0.tar.gz` | `d54a712b7b1d7708bc7a819a8e6e47b2fde9536f487b89ccbca295072a7d9943` | 662,225 |

Ports built from these files: `devel/catch`.

Packages: catch 2.13.10,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
