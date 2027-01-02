# opnsense-libyuv-src: provenance

The upstream source files of `graphics/libyuv` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/libyuv) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libyuv-5a9a6ea936085310f3b9fbd4a774868e6a984ec4.tar.gz` | `2b681f011a07827c27cb40156f5724a0d4972a61d5b8ad389adba27d7f5c22fb` | 620,901 |

Ports built from these files: `graphics/libyuv`.

Packages: libyuv 0.0.1903. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
