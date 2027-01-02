# opnsense-xorg-macros-src: provenance

The upstream source files of `devel/xorg-macros` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/xorg-macros) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/util/util-macros-1.20.2.tar.xz` | `9ac269eba24f672d7d7b3574e4be5f333d13f04a7712303b1821b2a51ac82e8e` | 83,592 |

Ports built from these files: `devel/xorg-macros`.

Packages: xorg-macros 1.20.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
