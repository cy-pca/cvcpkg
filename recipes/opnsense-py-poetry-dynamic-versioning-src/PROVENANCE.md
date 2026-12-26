# opnsense-py-poetry-dynamic-versioning-src: provenance

The upstream source files of `devel/py-poetry-dynamic-versioning` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-poetry-dynamic-versioning) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `poetry_dynamic_versioning-1.10.0.tar.gz` | `52bf9ed57f2d60f4250a1dfe43db7b8144541df2f3ae6e712d12b43ecda71f47` | 36,312 |

Ports built from these files: `devel/py-poetry-dynamic-versioning`.

Packages: py313-poetry-dynamic-versioning 1.10.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
