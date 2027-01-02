# opnsense-libcbor-src: provenance

The upstream source files of `devel/libcbor` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libcbor) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PJK-libcbor-v0.14.0_GH0.tar.gz` | `a8c1516e741562cf95aa4479c64916c3d4d2623e24fdc35e414e2320e7300aae` | 317,101 |

Ports built from these files: `devel/libcbor`.

Packages: libcbor 0.14.0. In the OPNsense 26.7 nano image: libcbor 0.14.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
