# opnsense-lzo2-src: provenance

The upstream source files of `archivers/lzo2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/lzo2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lzo-2.10.tar.gz` | `c0f892943208266f9b6543b3ae308fab6284c5c90e627931446fb49b4221a072` | 600,622 |

Ports built from these files: `archivers/lzo2`.

Packages: lzo2 2.10_2. In the OPNsense 26.7 nano image: lzo2 2.10_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
