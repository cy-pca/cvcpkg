# opnsense-py-frozenlist-src: provenance

The upstream source files of `devel/py-frozenlist` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-frozenlist) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `frozenlist-1.8.0.tar.gz` | `3ede829ed8d842f6cd48fc7081d7a41001a56f1f38603f9d49bf3020d59a31ad` | 45,875 |

Ports built from these files: `devel/py-frozenlist`.

Packages: py313-frozenlist 1.8.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
