# opnsense-py-aioquic-src: provenance

The upstream source files of `www/py-aioquic` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-aioquic) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `aioquic-1.3.0.tar.gz` | `28d070b2183e3e79afa9d4e7bd558960d0d53aeb98bc0cf0a358b279ba797c92` | 181,923 |

Ports built from these files: `www/py-aioquic`.

Packages: py313-aioquic 1.3.0_1. In the OPNsense 26.7 nano image: py313-aioquic 1.3.0_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
