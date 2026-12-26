# opnsense-libtasn1-src: provenance

The upstream source files of `security/libtasn1` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/libtasn1) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libtasn1-4.21.0.tar.gz` | `1d8a444a223cc5464240777346e125de51d8e6abf0b8bac742ac84609167dc87` | 1,816,537 |

Ports built from these files: `security/libtasn1`.

Packages: libtasn1 4.21.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
