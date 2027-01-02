# opnsense-py-flask-src: provenance

The upstream source files of `www/py-flask` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-flask) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `flask-3.1.3.tar.gz` | `0ef0e52b8a9cd932855379197dd8f94047b359ca0a78695144304cb45f87c9eb` | 759,004 |

Ports built from these files: `www/py-flask`.

Packages: py313-flask 3.1.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
