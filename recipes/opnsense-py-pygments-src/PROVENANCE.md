# opnsense-py-pygments-src: provenance

The upstream source files of `textproc/py-pygments` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-pygments) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pygments-2.20.0.tar.gz` | `6757cd03768053ff99f3039c1a36d6c0aa0b263438fcab17520b30a303a82b5f` | 4,955,991 |

Ports built from these files: `textproc/py-pygments`.

Packages: py313-pygments 2.20.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
