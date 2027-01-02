# opnsense-meson-python-src: provenance

The upstream source files of `devel/meson-python` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/meson-python) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `meson_python-0.18.0.tar.gz` | `c56a99ec9df669a40662fe46960321af6e4b14106c14db228709c1628e23848d` | 95,630 |

Ports built from these files: `devel/meson-python`.

Packages: py313-meson-python 0.18.0,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
