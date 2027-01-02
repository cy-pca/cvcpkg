# opnsense-mpfi-src: provenance

The upstream source files of `math/mpfi` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/math/mpfi) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mpfi-1.5.4.tar.bz2` | `d20ba56a8d57d0816f028be8b18a4aa909a068efcb9a260e69577939e4199752` | 456,917 |

Ports built from these files: `math/mpfi`.

Packages: mpfi 1.5.4_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
