# opnsense-rrdtool-src: provenance

The upstream source files of `databases/rrdtool` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/rrdtool) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `rrdtool-1.9.0.tar.gz` | `5e65385e51f4a7c4b42aa09566396c20e7e1a0a30c272d569ed029a81656e56b` | 2,972,593 |

Ports built from these files: `databases/rrdtool`.

Packages: rrdtool 1.9.0_1. In the OPNsense 26.7 nano image: rrdtool 1.9.0_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
