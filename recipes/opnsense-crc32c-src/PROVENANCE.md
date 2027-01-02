# opnsense-crc32c-src: provenance

The upstream source files of `devel/crc32c` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/crc32c) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `google-crc32c-1.1.2_GH0.tar.gz` | `ac07840513072b7fcebda6e821068aa04889018f24e10e46181068fb214d7e56` | 29,819 |

Ports built from these files: `devel/crc32c`.

Packages: crc32c 1.1.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
