# opnsense-py-mistune-src: provenance

The upstream source files of `textproc/py-mistune` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mistune) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mistune-3.2.1.tar.gz` | `7c8e5501d38bac1582e067e46c8343f17d57ea1aaa735823f3aba1fd59c88a28` | 98,003 |

Ports built from these files: `textproc/py-mistune`.

Packages: py313-mistune 3.2.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
