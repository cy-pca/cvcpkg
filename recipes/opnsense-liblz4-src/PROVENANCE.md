# opnsense-liblz4-src: provenance

The upstream source files of `archivers/liblz4` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/liblz4) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lz4-1.10.0.tar.gz` | `537512904744b35e232912055ccf8ec66d768639ff3abe5788d90d792ec5f48b` | 387,114 |

Ports built from these files: `archivers/liblz4`.

Packages: liblz4 1.10.0_2,1. In the OPNsense 26.7 nano image: liblz4 1.10.0_2,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
