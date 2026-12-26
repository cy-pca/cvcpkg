# opnsense-glib20-src: provenance

The upstream source files of `devel/glib20` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/glib20) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gnome/glib-2.86.4.tar.xz` | `d4e2b5d791d5015ffd8c6971ad8e975a0a55c1a14926cdb25cf843ff00682260` | 5,692,304 |

Ports built from these files: `devel/glib20`.

Packages: glib 2.86.4,2. In the OPNsense 26.7 nano image: glib 2.86.4,2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
