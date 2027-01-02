# opnsense-curl-src: provenance

The upstream source files of `ftp/curl` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/ftp/curl) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `curl-8.21.0.tar.xz` | `aa1b66a70eace83dc624508745646c08ae561de512ab403adffb93ac87fc72e6` | 2,882,336 |

Ports built from these files: `ftp/curl`.

Packages: curl 8.21.0. In the OPNsense 26.7 nano image: curl 8.21.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
