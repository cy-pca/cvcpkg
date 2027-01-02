# opnsense-meson-src: provenance

The upstream source files of `devel/meson` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/meson) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `meson-1.10.2.tar.gz` | `7890287d911dd4ee1ebd0efb61ed0321bfcd87c725df923a837cf90c6508f96b` | 2,422,765 |

Ports built from these files: `devel/meson`.

Packages: meson 1.10.2_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
