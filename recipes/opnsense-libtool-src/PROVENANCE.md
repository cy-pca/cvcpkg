# opnsense-libtool-src: provenance

The upstream source files of `devel/libtool` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libtool) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libtool-2.5.4.tar.xz` | `f81f5860666b0bc7d84baddefa60d1cb9fa6fceb2398cc3baca6afaa60266675` | 1,056,924 |

Ports built from these files: `devel/libltdl`, `devel/libtool`.

Packages: libltdl 2.5.4, libtool 2.5.4_1. In the OPNsense 26.7 nano image: libltdl 2.5.4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
