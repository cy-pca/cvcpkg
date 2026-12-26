# opnsense-py-mkdocs-material-src: provenance

The upstream source files of `textproc/py-mkdocs-material` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mkdocs-material) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mkdocs_material-9.7.6.tar.gz` | `00bdde50574f776d328b1862fe65daeaf581ec309bd150f7bff345a098c64a69` | 4,097,959 |

Ports built from these files: `textproc/py-mkdocs-material`.

Packages: py313-mkdocs-material 9.7.6. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
