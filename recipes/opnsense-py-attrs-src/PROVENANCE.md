# opnsense-py-attrs-src: provenance

The upstream source files of `devel/py-attrs` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-attrs) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `attrs-26.1.0.tar.gz` | `d03ceb89cb322a8fd706d4fb91940737b6642aa36998fe130a9bc96c985eff32` | 952,055 |

Ports built from these files: `devel/py-attrs`.

Packages: py313-attrs 26.1.0. In the OPNsense 26.7 nano image: py313-attrs 26.1.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
