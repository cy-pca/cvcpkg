# opnsense-dhcp6c-src: provenance

The upstream source files of `opnsense/dhcp6c` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/dhcp6c) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `opnsense-dhcp6c-v20260122_GH0.tar.gz` | `caa2206eef0b5e2e96c920420a2a32ebcf62d722fc26500b70c506555147dd70` | 152,772 |

Ports built from these files: `opnsense/dhcp6c`.

Packages: dhcp6c 20260122. In the OPNsense 26.7 nano image: dhcp6c 20260122.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
