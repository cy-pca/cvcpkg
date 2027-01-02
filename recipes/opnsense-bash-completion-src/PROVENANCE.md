# opnsense-bash-completion-src: provenance

The upstream source files of `shells/bash-completion` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/shells/bash-completion) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `bash-completion-2.17.0.tar.xz` | `dd9d825e496435fb3beba3ae7bea9f77e821e894667d07431d1d4c8c570b9e58` | 482,896 |

Ports built from these files: `shells/bash-completion`.

Packages: bash-completion 2.17.0_3,2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
