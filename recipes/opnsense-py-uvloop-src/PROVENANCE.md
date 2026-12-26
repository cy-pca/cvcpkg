# opnsense-py-uvloop-src: provenance

The upstream source files of `devel/py-uvloop` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-uvloop) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `uvloop-0.21.0.tar.gz` | `3bf12b0fda68447806a7ad847bfa591613177275d35b6724b1ee573faa3704e3` | 2,492,741 |

Ports built from these files: `devel/py-uvloop`.

Packages: py313-uvloop 0.21.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
