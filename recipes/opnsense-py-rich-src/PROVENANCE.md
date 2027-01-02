# opnsense-py-rich-src: provenance

The upstream source files of `textproc/py-rich` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-rich) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `Textualize-rich-v15.0.0_GH0.tar.gz` | `5e79a8738b4e4e552291253c69e32c695de38f24400b137b119d54385234526a` | 15,088,001 |

Ports built from these files: `textproc/py-rich`.

Packages: py313-rich 15.0.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
