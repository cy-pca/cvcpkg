# opnsense-libgit2-src: provenance

The upstream source files of `devel/libgit2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libgit2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libgit2-libgit2-v1.9.4_GH0.tar.gz` | `824b73bd13647800fe4b566a1008ae77fea0e3e3424edab632fcfd8c0b14ba8b` | 7,674,814 |

Ports built from these files: `devel/libgit2`.

Packages: libgit2 1.9.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
