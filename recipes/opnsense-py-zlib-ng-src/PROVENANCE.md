# opnsense-py-zlib-ng-src: provenance

The upstream source files of `archivers/py-zlib-ng` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/py-zlib-ng) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `zlib_ng-1.0.0.tar.gz` | `c753cea73f9e803c246e9bf01a59eb652897ed8a19334ada0f968394c7f61650` | 5,799,954 |

Ports built from these files: `archivers/py-zlib-ng`.

Packages: py313-zlib-ng 1.0.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
