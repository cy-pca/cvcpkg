# opnsense-pixman-src: provenance

The upstream source files of `x11/pixman` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/pixman) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pixman-0.46.4.tar.xz` | `a098c33924754ad43f981b740f6d576c70f9ed1006e12221b1845431ebce1239` | 660,536 |

Ports built from these files: `x11/pixman`.

Packages: pixman 0.46.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
