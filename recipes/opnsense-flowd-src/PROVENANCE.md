# opnsense-flowd-src: provenance

The upstream source files of `net-mgmt/flowd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net-mgmt/flowd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `flowd-0.9.1.tar.gz` | `3ce5e0bbf93b69b5de16b9ea644b38b8591948aadabfbbd6165a7ae505ccc10c` | 187,483 |

Ports built from these files: `net-mgmt/flowd`.

Packages: flowd 0.9.1_5. In the OPNsense 26.7 nano image: flowd 0.9.1_5.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
