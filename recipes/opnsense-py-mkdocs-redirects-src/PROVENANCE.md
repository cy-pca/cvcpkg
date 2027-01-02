# opnsense-py-mkdocs-redirects-src: provenance

The upstream source files of `textproc/py-mkdocs-redirects` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mkdocs-redirects) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mkdocs-mkdocs-redirects-v1.2.0_GH0.tar.gz` | `9af93a4449150d3b1ff6a0c254351beb8cb6451de23ea4538fa85bb862e841d2` | 7,434 |

Ports built from these files: `textproc/py-mkdocs-redirects`.

Packages: py313-mkdocs-redirects 1.2.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
