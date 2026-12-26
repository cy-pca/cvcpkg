# opnsense-bash-completion-zfs-src: provenance

The upstream source files of `shells/bash-completion-zfs` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/shells/bash-completion-zfs) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `bash-completion-zfs-2.4.1/zfs.in` | `64ad7c694d55bb82480ac68001e5bdba3202332157d421a420296bebf946a353` | 15,150 |

Ports built from these files: `shells/bash-completion-zfs`.

Packages: bash-completion-zfs 2.4.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
