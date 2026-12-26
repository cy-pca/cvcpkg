# opnsense-libmcrypt-src: provenance

The upstream source files of `security/libmcrypt` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/libmcrypt) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libmcrypt-2.5.8.tar.gz` | `e4eb6c074bbab168ac47b947c195ff8cef9d51a211cdd18ca9c9ef34d27a373e` | 1,335,178 |

Ports built from these files: `security/libmcrypt`.

Packages: libmcrypt 2.5.8_4. In the OPNsense 26.7 nano image: libmcrypt 2.5.8_4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
