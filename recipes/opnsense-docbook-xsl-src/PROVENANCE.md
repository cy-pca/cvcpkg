# opnsense-docbook-xsl-src: provenance

The upstream source files of `textproc/docbook-xsl` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/docbook-xsl) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `docbook-xsl-1.79.1.tar.bz2` | `725f452e12b296956e8bfb876ccece71eeecdd14b94f667f3ed9091761a4a968` | 21,967,928 |

Ports built from these files: `textproc/docbook-xsl`.

Packages: docbook-xsl 1.79.1_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
