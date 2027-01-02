# opnsense-poppler-src: provenance

The upstream source files of `graphics/poppler` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/poppler) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `poppler-26.04.0.tar.xz` | `b0955163114af96bc0106f68cb24daf973a629462453d8b82775f81b0d4e0693` | 2,032,180 |

Ports built from these files: `graphics/poppler`.

Packages: poppler 26.04.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
