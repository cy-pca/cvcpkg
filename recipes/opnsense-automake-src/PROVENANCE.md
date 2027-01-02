# opnsense-automake-src: provenance

The upstream source files of `devel/automake` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/automake) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `automake-1.18.1.tar.xz` | `168aa363278351b89af56684448f525a5bce5079d0b6842bd910fdd3f1646887` | 1,652,392 |

Ports built from these files: `devel/automake`.

Packages: automake 1.18.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
