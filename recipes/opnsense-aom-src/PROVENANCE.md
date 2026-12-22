# opnsense-aom-src: provenance

The upstream source files of `multimedia/aom` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/multimedia/aom) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libaom-3.14.0.tar.gz` | `55852c50eadc1a27229d4840ea14c84f20ede7d85d41cc5827434c63eea1436d` | 6,368,667 |

Ports built from these files: `multimedia/aom`.

Packages: aom 3.14.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
