# opnsense-cups-src: provenance

The upstream source files of `print/cups` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/cups) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cups-2.4.19-source.tar.gz` | `820984b12a67f98705785aae2dd1347fe0ac097828001d4583ff64574aed6389` | 7,950,335 |

Ports built from these files: `print/cups`.

Packages: cups 2.4.19_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
