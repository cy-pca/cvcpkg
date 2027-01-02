# opnsense-py-flask-restful-src: provenance

The upstream source files of `www/py-flask-restful` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-flask-restful) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `Flask-RESTful-0.3.9.tar.gz` | `ccec650b835d48192138c85329ae03735e6ced58e9b2d9c2146d6c84c06fa53e` | 109,589 |

Ports built from these files: `www/py-flask-restful`.

Packages: py313-Flask-RESTful 0.3.9_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
