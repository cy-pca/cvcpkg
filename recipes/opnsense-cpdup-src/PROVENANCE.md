# opnsense-cpdup-src: provenance

The upstream source files of `sysutils/cpdup` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/cpdup) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `DragonFlyBSD-cpdup-1.22-v1.22_GH0.tar.gz` | `2dbfa16a080f8dce1be64a511e785b8491e59be8a0f3d1cef035d08147cc4793` | 44,126 |

Ports built from these files: `sysutils/cpdup`.

Packages: cpdup 1.22_1. In the OPNsense 26.7 nano image: cpdup 1.22_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
