# opnsense-libunistring-src: provenance

The upstream source files of `devel/libunistring` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libunistring) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libunistring-1.4.2.tar.xz` | `5b46e74377ed7409c5b75e7a96f95377b095623b689d8522620927964a41499c` | 2,786,084 |

Ports built from these files: `devel/libunistring`.

Packages: libunistring 1.4.2. In the OPNsense 26.7 nano image: libunistring 1.4.2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
