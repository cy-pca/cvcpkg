# opnsense-dhcrelay-src: provenance

The upstream source files of `opnsense/dhcrelay` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/dhcrelay) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `opnsense-dhcrelay-1.0_GH0.tar.gz` | `a09e4fe55f272f13d51892123eda5c09da743ead450fde25cf427d3fcec7b734` | 40,499 |

Ports built from these files: `opnsense/dhcrelay`.

Packages: dhcrelay 1.0. In the OPNsense 26.7 nano image: dhcrelay 1.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
