# opnsense-py-flask-jwt-src: provenance

The upstream source files of `www/py-flask-jwt` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-flask-jwt) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `Flask-JWT-0.3.2.tar.gz` | `49c0672fbde0f1cd3374bd834918d28956e3c521c7e00089cdc5380d323bd0ad` | 9,892 |

Ports built from these files: `www/py-flask-jwt`.

Packages: py313-Flask-JWT 0.3.2_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
