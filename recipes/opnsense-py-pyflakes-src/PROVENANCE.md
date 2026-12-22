# opnsense-py-pyflakes-src: provenance

The upstream source files of `devel/py-pyflakes` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pyflakes) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pyflakes-3.4.0.tar.gz` | `b24f96fafb7d2ab0ec5075b7350b3d2d2218eab42003821c06344973d3ea2f58` | 64,669 |

Ports built from these files: `devel/py-pyflakes`.

Packages: py313-pyflakes 3.4.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
