# opnsense-gettext-src: provenance

The upstream source files of `devel/gettext` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/gettext) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gettext-1.0.tar.xz` | `71132a3fb71e68245b8f2ac4e9e97137d3e5c02f415636eb508ae607bc01add7` | 10,721,600 |

Ports built from these files: `devel/gettext-runtime`, `devel/gettext-tools`, `devel/libtextstyle`.

Packages: gettext-runtime 1.0_1, gettext-tools 1.0, libtextstyle 1.0. In the OPNsense 26.7 nano image: gettext-runtime 1.0_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
