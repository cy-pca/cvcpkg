# opnsense-py-docutils-src: provenance

The upstream source files of `textproc/py-docutils` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-docutils) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `docutils-0.21.2.tar.gz` | `3a6b18732edf182daa3cd12775bbb338cf5691468f91eeeb109deff6ebfa986f` | 2,204,444 |

Ports built from these files: `textproc/py-docutils`.

Packages: py313-docutils 0.21.2,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
