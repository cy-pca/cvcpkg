# opnsense-py-gunicorn-src: provenance

The upstream source files of `www/py-gunicorn` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-gunicorn) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gunicorn-26.0.0.tar.gz` | `ca9346f85e3a4aeeb64d491045c16b9a35647abd37ea15efe53080eb8b090baf` | 727,286 |

Ports built from these files: `www/py-gunicorn`.

Packages: py313-gunicorn 26.0.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
