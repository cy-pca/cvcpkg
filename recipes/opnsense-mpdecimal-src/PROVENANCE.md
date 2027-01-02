# opnsense-mpdecimal-src: provenance

The upstream source files of `math/mpdecimal` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/math/mpdecimal) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mpdecimal-4.0.1.tar.gz` | `96d33abb4bb0070c7be0fed4246cd38416188325f820468214471938545b1ac8` | 316,268 |

Ports built from these files: `math/mpdecimal`.

Packages: mpdecimal 4.0.1. In the OPNsense 26.7 nano image: mpdecimal 4.0.1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
