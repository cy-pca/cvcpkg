# opnsense-py-coverage-src: provenance

The upstream source files of `devel/py-coverage` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-coverage) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `coverage-7.9.2.tar.gz` | `997024fa51e3290264ffd7492ec97d0690293ccd2b45a6cd7d82d945a4a80c8b` | 813,556 |

Ports built from these files: `devel/py-coverage`.

Packages: py313-coverage 7.9.2_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
