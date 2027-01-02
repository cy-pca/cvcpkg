# opnsense-strongswan-src: provenance

The upstream source files of `security/strongswan` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/strongswan) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `strongswan-6.0.7.tar.bz2` | `e518e34e159514f4c6ba80d1f926cb151e0dd4e3a1d94213171234b8b9ae6f55` | 4,939,164 |

Ports built from these files: `security/strongswan`.

Packages: strongswan 6.0.7. In the OPNsense 26.7 nano image: strongswan 6.0.7.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
