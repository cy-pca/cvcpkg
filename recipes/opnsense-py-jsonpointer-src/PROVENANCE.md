# opnsense-py-jsonpointer-src: provenance

The upstream source files of `devel/py-jsonpointer` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-jsonpointer) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `jsonpointer-2.0.tar.gz` | `c192ba86648e05fdae4f08a17ec25180a9aef5008d973407b581798a83975362` | 8,699 |

Ports built from these files: `devel/py-jsonpointer`.

Packages: py313-jsonpointer 2.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
