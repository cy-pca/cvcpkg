# opnsense-easy-rsa-src: provenance

The upstream source files of `security/easy-rsa` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/easy-rsa) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `EasyRSA-3.2.6.tgz` | `c2572990ce91112eef8d1b8e4a3b58790da95b68501785c621f69121dfbd22d7` | 93,543 |

Ports built from these files: `security/easy-rsa`.

Packages: easy-rsa 3.2.6,1. In the OPNsense 26.7 nano image: easy-rsa 3.2.6,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
