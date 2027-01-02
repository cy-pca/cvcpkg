# opnsense-libucl-src: provenance

The upstream source files of `textproc/libucl` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/libucl) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `vstakhov-libucl-0.9.4_GH0.tar.gz` | `319d8ff13441f55d91cd7f3708a54bd03779733e26958c2346c5109014520aaf` | 2,049,442 |

Ports built from these files: `textproc/libucl`.

Packages: libucl 0.9.4. In the OPNsense 26.7 nano image: libucl 0.9.4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
