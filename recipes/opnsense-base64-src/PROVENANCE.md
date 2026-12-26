# opnsense-base64-src: provenance

The upstream source files of `devel/base64` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/base64) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `aklomp-base64-v0.5.2_GH0.tar.gz` | `723a0f9f4cf44cf79e97bcc315ec8f85e52eb104c8882942c3f2fba95acc080d` | 104,531 |

Ports built from these files: `devel/base64`.

Packages: libbase64 0.5.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
