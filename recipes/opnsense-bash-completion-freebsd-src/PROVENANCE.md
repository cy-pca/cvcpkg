# opnsense-bash-completion-freebsd-src: provenance

The upstream source files of `shells/bash-completion-freebsd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/shells/bash-completion-freebsd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `0mp-bash-completion-freebsd-1.5.0_GH0.tar.gz` | `dea1e5b9aeab34ff87e7fdf14e64677f5bf7958e770bf03f2635b422d87f771c` | 7,167 |

Ports built from these files: `shells/bash-completion-freebsd`.

Packages: bash-completion-freebsd 1.5.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
