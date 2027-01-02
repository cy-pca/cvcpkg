# opnsense-py-xmlschema-src: provenance

The upstream source files of `textproc/py-xmlschema` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-xmlschema) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xmlschema-4.3.1.tar.gz` | `853effdfaf127849d4724368c17bd669e7f1486e15a0376404ad7954ec31a338` | 646,611 |

Ports built from these files: `textproc/py-xmlschema`.

Packages: py313-xmlschema 4.3.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
