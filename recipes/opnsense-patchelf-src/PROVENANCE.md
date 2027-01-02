# opnsense-patchelf-src: provenance

The upstream source files of `sysutils/patchelf` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/patchelf) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `patchelf-0.18.0.tar.bz2` | `1952b2a782ba576279c211ee942e341748fdb44997f704dd53def46cd055470b` | 423,290 |

Ports built from these files: `sysutils/patchelf`.

Packages: patchelf 0.18.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
