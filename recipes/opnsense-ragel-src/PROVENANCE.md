# opnsense-ragel-src: provenance

The upstream source files of `devel/ragel` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/ragel) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ragel-6.10.tar.gz` | `5f156edb65d20b856d638dd9ee2dfb43285914d9aa2b6ec779dac0270cd56c3f` | 1,232,993 |

Ports built from these files: `devel/ragel`.

Packages: ragel 6.10_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
