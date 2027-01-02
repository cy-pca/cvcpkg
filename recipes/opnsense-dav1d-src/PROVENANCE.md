# opnsense-dav1d-src: provenance

The upstream source files of `multimedia/dav1d` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/multimedia/dav1d) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `dav1d-1.5.3.tar.bz2` | `e099f53253f6c247580c554d53a13f1040638f2066edc3c740e4c2f15174ce22` | 1,217,030 |

Ports built from these files: `multimedia/dav1d`.

Packages: dav1d 1.5.3_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
