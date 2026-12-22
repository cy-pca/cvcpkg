# opnsense-py-mkdocs-get-deps-src: provenance

The upstream source files of `textproc/py-mkdocs-get-deps` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mkdocs-get-deps) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mkdocs_get_deps-0.2.2.tar.gz` | `8ee8d5f316cdbbb2834bc1df6e69c08fe769a83e040060de26d3c19fad3599a1` | 11,047 |

Ports built from these files: `textproc/py-mkdocs-get-deps`.

Packages: py313-mkdocs-get-deps 0.2.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
