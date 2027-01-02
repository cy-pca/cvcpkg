# opnsense-zopfli-src: provenance

The upstream source files of `archivers/zopfli` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/zopfli) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `google-zopfli-zopfli-1.0.3_GH0.tar.gz` | `e955a7739f71af37ef3349c4fa141c648e8775bceb2195be07e86f8e638814bd` | 195,227 |

Ports built from these files: `archivers/zopfli`.

Packages: zopfli 1.0.3_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
