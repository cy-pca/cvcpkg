# opnsense-py-setproctitle-src: provenance

The upstream source files of `devel/py-setproctitle` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-setproctitle) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `setproctitle-1.3.7.tar.gz` | `bc2bc917691c1537d5b9bca1468437176809c7e11e5694ca79a9ca12345dcb9e` | 27,002 |

Ports built from these files: `devel/py-setproctitle`.

Packages: py313-setproctitle 1.3.7. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
