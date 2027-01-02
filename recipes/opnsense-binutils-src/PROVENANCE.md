# opnsense-binutils-src: provenance

The upstream source files of `devel/binutils` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/binutils) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `binutils-with-gold-2.44.tar.lz` | `d6f36423d29bc301da6a4f60eea0947c908d6786457dd49c5fcc1a9263a41b20` | 28,130,917 |

Ports built from these files: `devel/binutils`.

Packages: binutils 2.44,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
