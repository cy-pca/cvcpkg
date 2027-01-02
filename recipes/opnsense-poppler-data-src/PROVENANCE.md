# opnsense-poppler-data-src: provenance

The upstream source files of `graphics/poppler-data` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/poppler-data) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `poppler-data-0.4.12.tar.gz` | `c835b640a40ce357e1b83666aabd95edffa24ddddd49b8daff63adb851cdab74` | 4,504,754 |

Ports built from these files: `graphics/poppler-data`.

Packages: poppler-data 0.4.12. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
