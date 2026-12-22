# opnsense-py-cfgv-src: provenance

The upstream source files of `devel/py-cfgv` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-cfgv) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cfgv-3.5.0.tar.gz` | `d5b1034354820651caa73ede66a6294d6e95c1b00acc5e9b098e917404669132` | 7,334 |

Ports built from these files: `devel/py-cfgv`.

Packages: py313-cfgv 3.5.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
