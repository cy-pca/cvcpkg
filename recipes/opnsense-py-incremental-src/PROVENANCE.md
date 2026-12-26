# opnsense-py-incremental-src: provenance

The upstream source files of `devel/py-incremental` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-incremental) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `incremental-24.11.0.tar.gz` | `87d3480dbb083c1d736222511a8cf380012a8176c2456d01ef483242abbbcf8c` | 24,000 |

Ports built from these files: `devel/py-incremental`.

Packages: py313-incremental 24.11.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
