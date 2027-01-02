# opnsense-py-rfc3987-src: provenance

The upstream source files of `www/py-rfc3987` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-rfc3987) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `rfc3987-1.3.8.tar.gz` | `d3c4d257a560d544e9826b38bc81db676890c79ab9d7ac92b39c7a253d5ca733` | 20,700 |

Ports built from these files: `www/py-rfc3987`.

Packages: py313-rfc3987 1.3.8_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
