# opnsense-dejagnu-src: provenance

The upstream source files of `misc/dejagnu` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/misc/dejagnu) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `dejagnu-1.6.3.tar.gz` | `87daefacd7958b4a69f88c6856dbd1634261963c414079d0c371f589cd66a2e3` | 622,059 |

Ports built from these files: `misc/dejagnu`.

Packages: dejagnu 1.6.3_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
