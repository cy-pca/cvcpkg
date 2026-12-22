# opnsense-gmake-src: provenance

The upstream source files of `devel/gmake` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/gmake) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `make-4.4.1.tar.lz` | `8814ba072182b605d156d7589c19a43b89fc58ea479b9355146160946f8cf6e9` | 1,305,648 |

Ports built from these files: `devel/gmake`.

Packages: gmake 4.4.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
