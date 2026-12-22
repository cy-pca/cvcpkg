# opnsense-ipython-src: provenance

The upstream source files of `devel/ipython` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/ipython) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ipython-9.13.0.tar.gz` | `7e834b6afc99f020e3f05966ced34792f40267d64cb1ea9043886dab0dde5967` | 4,430,549 |

Ports built from these files: `devel/ipython`.

Packages: py313-ipython 9.13.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
