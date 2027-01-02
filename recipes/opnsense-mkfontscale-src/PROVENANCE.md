# opnsense-mkfontscale-src: provenance

The upstream source files of `x11-fonts/mkfontscale` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11-fonts/mkfontscale) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/app/mkfontscale-1.2.4.tar.xz` | `a01492a17a9b6c0ee3f92ee578850e305315b9f298da5f006a1cd4b51db01a5e` | 152,700 |

Ports built from these files: `x11-fonts/mkfontscale`.

Packages: mkfontscale 1.2.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
