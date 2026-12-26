# opnsense-py-google-crc32c-src: provenance

The upstream source files of `devel/py-google-crc32c` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-google-crc32c) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `google_crc32c-1.8.0.tar.gz` | `a428e25fb7691024de47fecfbff7ff957214da51eddded0da0ae0e0f03a2cf79` | 14,192 |

Ports built from these files: `devel/py-google-crc32c`.

Packages: py313-google-crc32c 1.8.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
