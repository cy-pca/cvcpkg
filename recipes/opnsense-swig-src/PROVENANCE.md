# opnsense-swig-src: provenance

The upstream source files of `devel/swig` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/swig) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `swig-4.4.1.tar.gz` | `40162a706c56f7592d08fd52ef5511cb7ac191f3593cf07306a0a554c6281fcf` | 8,658,358 |

Ports built from these files: `devel/swig`.

Packages: swig 4.4.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
