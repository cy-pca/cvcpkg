# opnsense-libpsl-src: provenance

The upstream source files of `dns/libpsl` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/libpsl) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libpsl-0.21.5.tar.lz` | `9a9f6a8c6edba650cf9ea55475cd172dd28487316804e9c73202d97572cd3a2d` | 2,016,549 |

Ports built from these files: `dns/libpsl`.

Packages: libpsl 0.21.5_2. In the OPNsense 26.7 nano image: libpsl 0.21.5_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
