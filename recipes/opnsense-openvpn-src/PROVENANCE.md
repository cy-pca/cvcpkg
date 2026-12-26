# opnsense-openvpn-src: provenance

The upstream source files of `security/openvpn` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/openvpn) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `openvpn-2.7.5.tar.gz` | `c6864b3c7d4e059c7d6ce22d1b5fa646c8b379a06af872eeb9792b6083a44ac4` | 2,101,063 |

Ports built from these files: `security/openvpn`.

Packages: openvpn 2.7.5. In the OPNsense 26.7 nano image: openvpn 2.7.5.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
