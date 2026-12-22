# opnsense-json-c-src: provenance

The upstream source files of `devel/json-c` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/json-c) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `json-c-0.18.tar.gz` | `876ab046479166b869afc6896d288183bbc0e5843f141200c677b3e8dfb11724` | 401,788 |

Ports built from these files: `devel/json-c`.

Packages: json-c 0.18. In the OPNsense 26.7 nano image: json-c 0.18.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
