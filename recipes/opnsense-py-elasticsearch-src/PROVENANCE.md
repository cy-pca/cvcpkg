# opnsense-py-elasticsearch-src: provenance

The upstream source files of `textproc/py-elasticsearch` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-elasticsearch) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `elasticsearch-9.4.0.tar.gz` | `95e38e130b1d01438b19343dfa0458e1857a7df8e2e30cbf23a72182b03f05ff` | 907,191 |

Ports built from these files: `textproc/py-elasticsearch`.

Packages: py313-elasticsearch 9.4.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
