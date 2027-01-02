# opnsense-py-identify-src: provenance

The upstream source files of `devel/py-identify` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-identify) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `identify-2.6.19.tar.gz` | `6be5020c38fcb07da56c53733538a3081ea5aa70d36a156f83044bfbf9173842` | 99,567 |

Ports built from these files: `devel/py-identify`.

Packages: py313-identify 2.6.19. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
