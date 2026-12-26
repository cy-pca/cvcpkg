# opnsense-xmlcharent-src: provenance

The upstream source files of `textproc/xmlcharent` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/xmlcharent) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xmlcharent-0.3.zip` | `d73b6bee025a031fd641679652b852c8add72d834e4085f5c9351c2c5d4b51be` | 29,705 |

Ports built from these files: `textproc/xmlcharent`.

Packages: xmlcharent 0.3_2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
