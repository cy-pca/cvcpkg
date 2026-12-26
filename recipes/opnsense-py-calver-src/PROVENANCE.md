# opnsense-py-calver-src: provenance

The upstream source files of `devel/py-calver` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-calver) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `calver-2025.10.20.tar.gz` | `c98b376c2424642224d456b2f70c51402343e008c63d204634665e1a2a2835f5` | 8,101 |

Ports built from these files: `devel/py-calver`.

Packages: py313-calver 2025.10.20. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
