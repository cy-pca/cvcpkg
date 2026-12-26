# opnsense-kea-src: provenance

The upstream source files of `net/kea` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/kea) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `kea-3.0.3.tar.xz` | `09702ddb078b637e85de9236cbedd3fb9d7af7c6e797026c538b45748ad4d631` | 6,638,984 |

Ports built from these files: `net/kea`.

Packages: kea 3.0.3. In the OPNsense 26.7 nano image: kea 3.0.3.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
