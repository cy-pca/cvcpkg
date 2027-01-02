# opnsense-python313-src: provenance

The upstream source files of `lang/python313` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/python313) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `python/Python-3.13.14.tar.xz` | `639e43243c620a308f968213df9e00f2f8f62332f7adbaa7a7eeb9783057c690` | 23,021,880 |

Ports built from these files: `databases/py-gdbm`, `databases/py-sqlite3`, `lang/python313`, `x11-toolkits/py-tkinter`.

Packages: py313-gdbm 3.13.14_10, py313-sqlite3 3.13.14_10, py313-tkinter 3.13.14_11, python313 3.13.14. In the OPNsense 26.7 nano image: py313-sqlite3 3.13.14_10, python313 3.13.14.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
