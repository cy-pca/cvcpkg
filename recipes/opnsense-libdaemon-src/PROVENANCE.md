# opnsense-libdaemon-src: provenance

The upstream source files of `devel/libdaemon` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libdaemon) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libdaemon-0.14.tar.gz` | `fd23eb5f6f986dcc7e708307355ba3289abe03cc381fc47a80bca4a50aa6b834` | 340,474 |

Ports built from these files: `devel/libdaemon`.

Packages: libdaemon 0.14_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
