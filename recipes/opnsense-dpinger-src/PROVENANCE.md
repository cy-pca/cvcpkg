# opnsense-dpinger-src: provenance

The upstream source files of `net/dpinger` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/dpinger) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `dennypage-dpinger-v3.4_GH0.tar.gz` | `871d7aebfea3d5c370d5e416b553cac803323347f1718fac33beaed9a1d0b7c8` | 17,901 |

Ports built from these files: `net/dpinger`.

Packages: dpinger 3.4. In the OPNsense 26.7 nano image: dpinger 3.4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
