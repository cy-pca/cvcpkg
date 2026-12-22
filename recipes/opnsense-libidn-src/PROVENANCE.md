# opnsense-libidn-src: provenance

The upstream source files of `dns/libidn` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/libidn) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libidn-1.43.tar.gz` | `bdc662c12d041b2539d0e638f3a6e741130cdb33a644ef3496963a443482d164` | 2,535,228 |

Ports built from these files: `dns/libidn`.

Packages: libidn 1.43. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
