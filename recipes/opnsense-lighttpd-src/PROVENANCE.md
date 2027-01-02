# opnsense-lighttpd-src: provenance

The upstream source files of `www/lighttpd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/lighttpd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lighttpd-1.4.85.tar.xz` | `18de51b393bac4a6827879e1a7ff377c169e414bae92cd245091d80fc2601d13` | 897,120 |

Ports built from these files: `www/lighttpd`.

Packages: lighttpd 1.4.85. In the OPNsense 26.7 nano image: lighttpd 1.4.85.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
