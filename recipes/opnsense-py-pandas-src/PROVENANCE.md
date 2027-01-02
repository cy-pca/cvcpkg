# opnsense-py-pandas-src: provenance

The upstream source files of `math/py-pandas` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/math/py-pandas) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pandas-2.3.3.tar.gz` | `e05e1af93b977f7eafa636d043f9f94c7ee3ac81af99c13508215942e64c993b` | 4,495,223 |

Ports built from these files: `math/py-pandas`.

Packages: py313-pandas 2.3.3_3,1. In the OPNsense 26.7 nano image: py313-pandas 2.3.3_3,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
