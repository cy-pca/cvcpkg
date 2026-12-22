# opnsense-py-executing-src: provenance

The upstream source files of `devel/py-executing` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-executing) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `executing-2.2.1.tar.gz` | `3632cc370565f6648cc328b32435bd120a1e4ebb20c77e3fdde9a13cd1e533c4` | 1,129,488 |

Ports built from these files: `devel/py-executing`.

Packages: py313-executing 2.2.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
