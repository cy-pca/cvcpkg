# opnsense-flock-src: provenance

The upstream source files of `sysutils/flock` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/flock) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `util-linux-2.37.2.tar.gz` | `15db966474e459b33fa390a6b892190a92079a73ca45384cde4c86e6ed265a86` | 12,232,498 |

Ports built from these files: `sysutils/flock`.

Packages: flock 2.37.2_1. In the OPNsense 26.7 nano image: flock 2.37.2_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
