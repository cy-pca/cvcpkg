# opnsense-py-pyproject-metadata-src: provenance

The upstream source files of `devel/py-pyproject-metadata` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pyproject-metadata) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pyproject_metadata-0.11.0.tar.gz` | `c72fa49418bb7c5a10f25e050c418009898d1c051721d19f98a6fb6da59a66cf` | 43,799 |

Ports built from these files: `devel/py-pyproject-metadata`.

Packages: py313-pyproject-metadata 0.11.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
