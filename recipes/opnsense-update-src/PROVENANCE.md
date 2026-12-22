# opnsense-update-src: provenance

The upstream source files of `opnsense/update` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/update) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `opnsense-update-26.7_GH0.tar.gz` | `97bf1b102772898cb5bda81a4182ff2991c17167b62f650e3a51016f8e9c6a03` | 30,458 |

Ports built from these files: `opnsense/update`.

Packages: opnsense-update 26.7. In the OPNsense 26.7 nano image: opnsense-update 26.7.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
