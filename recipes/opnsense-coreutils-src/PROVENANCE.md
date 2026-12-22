# opnsense-coreutils-src: provenance

The upstream source files of `sysutils/coreutils` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/coreutils) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `coreutils-9.9.tar.xz` | `19bcb6ca867183c57d77155eae946c5eced88183143b45ca51ad7d26c628ca75` | 6,295,160 |

Ports built from these files: `sysutils/coreutils`.

Packages: coreutils 9.9. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
