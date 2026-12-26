# opnsense-py-lark-src: provenance

The upstream source files of `devel/py-lark` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-lark) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lark-1.3.1.tar.gz` | `b426a7a6d6d53189d318f2b6236ab5d6429eaf09259f1ca33eb716eed10d2905` | 382,732 |

Ports built from these files: `devel/py-lark`.

Packages: py313-lark 1.3.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
