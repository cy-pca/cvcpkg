# opnsense-xcb-proto-src: provenance

The upstream source files of `x11/xcb-proto` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/xcb-proto) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xcb-proto-1.17.0.tar.xz` | `2c1bacd2110f4799f74de6ebb714b94cf6f80fb112316b1219480fd22562148c` | 151,748 |

Ports built from these files: `x11/xcb-proto`.

Packages: xcb-proto 1.17.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
