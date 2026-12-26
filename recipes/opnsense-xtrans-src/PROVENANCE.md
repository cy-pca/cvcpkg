# opnsense-xtrans-src: provenance

The upstream source files of `x11/xtrans` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/xtrans) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/lib/4e6763a5914c.patch` | `cd4b2f8f98b43ae04eb3e4046668d9aa1374e065b836ea6a51f029e0658794ae` | 1,347 |
| `xorg/lib/xtrans-1.6.0.tar.xz` | `faafea166bf2451a173d9d593352940ec6404145c5d1da5c213423ce4d359e92` | 177,156 |

Ports built from these files: `x11/xtrans`.

Packages: xtrans 1.6.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
