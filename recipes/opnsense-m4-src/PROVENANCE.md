# opnsense-m4-src: provenance

The upstream source files of `devel/m4` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/m4) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `m4-1.4.21.tar.xz` | `f25c6ab51548a73a75558742fb031e0625d6485fe5f9155949d6486a2408ab66` | 2,080,016 |

Ports built from these files: `devel/m4`.

Packages: m4 1.4.21,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
