# opnsense-zstd-src: provenance

The upstream source files of `archivers/zstd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/zstd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `6af3842118ea5325480b403213b2a9fbed3d3d74.diff` | `505a0dc5d6b9a3e6d5eba26a90dfc6b488908bbd8a616229aa4f4a04c357883b` | 53,062 |
| `zstd-1.5.7.tar.zst` | `5b331d961d6989dc21bb03397fc7a2a4d86bc65a14adc5ffbbce050354e30fd2` | 1,862,563 |

Ports built from these files: `archivers/zstd`.

Packages: zstd 1.5.7_2. In the OPNsense 26.7 nano image: zstd 1.5.7_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
