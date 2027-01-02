# opnsense-py-pygobject-src: provenance

The upstream source files of `devel/py-pygobject` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pygobject) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gnome/pygobject-3.54.5.tar.gz` | `b6656f6348f5245606cf15ea48c384c7f05156c75ead206c1b246c80a22fb585` | 1,274,658 |

Ports built from these files: `devel/py-pygobject`, `devel/pygobject-common`.

Packages: py313-pygobject 3.54.5_1, pygobject-common 3.54.5_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
