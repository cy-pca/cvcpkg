# opnsense-ghostscript10-src: provenance

The upstream source files of `print/ghostscript10` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/ghostscript10) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ghostscript-10.07.1.tar.xz` | `1cdb766de8db8f1e589c817f09c5855ea5f65dfc8540e465a69ac14c18416025` | 69,012,308 |

Ports built from these files: `print/ghostscript10`.

Packages: ghostscript10 10.07.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
