# opnsense-teckit-src: provenance

The upstream source files of `textproc/teckit` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/teckit) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `teckit-2.5.11.tar.gz` | `aebd8487fb8298dd6e8768b899887768b160ec6ed3a334795e493f80f8614ed4` | 2,123,428 |

Ports built from these files: `textproc/teckit`.

Packages: teckit 2.5.11_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
