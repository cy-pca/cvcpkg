# opnsense-py-blinker-src: provenance

The upstream source files of `devel/py-blinker` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-blinker) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `blinker-1.9.0.tar.gz` | `b4ce2265a7abece45e7cc896e98dbebe6cead56bcf805a3d23136d145f5445bf` | 22,460 |

Ports built from these files: `devel/py-blinker`.

Packages: py313-blinker 1.9.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
