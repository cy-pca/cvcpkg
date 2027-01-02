# opnsense-py-referencing-src: provenance

The upstream source files of `devel/py-referencing` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-referencing) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `referencing-0.37.0.tar.gz` | `44aefc3142c5b842538163acb373e24cce6632bd54bdb01b21ad5863489f50d8` | 78,036 |

Ports built from these files: `devel/py-referencing`.

Packages: py313-referencing 0.37.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
