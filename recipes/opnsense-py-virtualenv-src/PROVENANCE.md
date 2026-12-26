# opnsense-py-virtualenv-src: provenance

The upstream source files of `devel/py-virtualenv` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-virtualenv) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pypa-virtualenv-21.2.3_GH0.tar.gz` | `2bc571a72108fcc2c2bfe49e8164f0138f18b1e50695694db63cfd237beb459d` | 6,662,298 |

Ports built from these files: `devel/py-virtualenv`.

Packages: py313-virtualenv 21.2.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
