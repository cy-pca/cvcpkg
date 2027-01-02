# opnsense-beep-src: provenance

The upstream source files of `audio/beep` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/audio/beep) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `beep-1.0.tar.gz` | `c25d2044d37adad08076d9d87543331650defaaaf1e13a144d4597d9c86ec80c` | 3,537 |

Ports built from these files: `audio/beep`.

Packages: beep 1.0_2. In the OPNsense 26.7 nano image: beep 1.0_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
