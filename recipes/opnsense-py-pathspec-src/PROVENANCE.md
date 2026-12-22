# opnsense-py-pathspec-src: provenance

The upstream source files of `devel/py-pathspec` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pathspec) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pathspec-1.1.1.tar.gz` | `17db5ecd524104a120e173814c90367a96a98d07c45b2e10c2f3919fff91bf5a` | 135,180 |

Ports built from these files: `devel/py-pathspec`.

Packages: py313-pathspec 1.1.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
