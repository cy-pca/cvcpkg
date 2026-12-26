# opnsense-py-cherrypy-src: provenance

The upstream source files of `www/py-cherrypy` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-cherrypy) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cherrypy-18.10.0.tar.gz` | `6c70e78ee11300e8b21c0767c542ae6b102a49cac5cfd4e3e313d7bb907c5891` | 633,708 |

Ports built from these files: `www/py-cherrypy`.

Packages: py313-cherrypy 18.10.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
