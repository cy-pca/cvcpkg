# opnsense-cmake-core-src: provenance

The upstream source files of `devel/cmake-core` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/cmake-core) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `2bb8c6aec74bb658b9ef7b8b3c8db75f2fb6c2b5.diff` | `7c9b2bbb3c95aff4649c884ba31114ac0a177d512ef6a0684e30ff275383a676` | 2,912 |
| `cmake-3.31.12.tar.gz` | `5f3fd5a54dfa65602bdbed64f981a72673cc19f2d304cc2955cf0dfa0cfd8272` | 11,715,065 |

Ports built from these files: `devel/cmake-core`.

Packages: cmake-core 3.31.12_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
