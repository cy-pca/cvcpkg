# opnsense-colordiff-src: provenance

The upstream source files of `textproc/colordiff` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/colordiff) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `colordiff-1.0.22.tar.gz` | `93a9f8b83a19cd61d1f7f306f8ddebea8f5ea11f3a4d236ec843ba50cea58dea` | 25,032 |

Ports built from these files: `textproc/colordiff`.

Packages: colordiff 1.0.22. In the OPNsense 26.7 nano image: colordiff 1.0.22.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
