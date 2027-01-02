# opnsense-py-pydantic-src: provenance

The upstream source files of `devel/py-pydantic` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pydantic) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pydantic-1.10.20.tar.gz` | `8dbb8fb6f0ee469c197047e5e69f51677f0bf6297619c98c814a22965a5486d4` | 356,518 |

Ports built from these files: `devel/py-pydantic`.

Packages: py313-pydantic 1.10.20_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
