# opnsense-py-filelock-src: provenance

The upstream source files of `sysutils/py-filelock` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/py-filelock) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `filelock-3.29.1.tar.gz` | `d97e6b1b9757569626c58caa07dc4beb1613f4a2938b1e8cc81afca398906c9e` | 59,335 |

Ports built from these files: `sysutils/py-filelock`.

Packages: py313-filelock 3.29.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
