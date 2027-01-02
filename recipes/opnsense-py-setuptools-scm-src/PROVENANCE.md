# opnsense-py-setuptools-scm-src: provenance

The upstream source files of `devel/py-setuptools-scm` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-setuptools-scm) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `setuptools_scm-9.2.2.tar.gz` | `1c674ab4665686a0887d7e24c03ab25f24201c213e82ea689d2f3e169ef7ef57` | 203,385 |

Ports built from these files: `devel/py-setuptools-scm`.

Packages: py313-setuptools-scm 9.2.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
