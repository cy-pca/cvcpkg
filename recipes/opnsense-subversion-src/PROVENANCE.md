# opnsense-subversion-src: provenance

The upstream source files of `devel/subversion` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/subversion) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `subversion-1.14.5.tar.bz2` | `e78a29e7766b8b7b354497d08f71a55641abc53675ce1875584781aae35644a1` | 8,675,355 |

Ports built from these files: `devel/subversion`.

Packages: subversion 1.14.5_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
