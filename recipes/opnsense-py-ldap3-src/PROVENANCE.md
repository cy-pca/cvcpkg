# opnsense-py-ldap3-src: provenance

The upstream source files of `net/py-ldap3` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/py-ldap3) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ldap3-2.9.1.tar.gz` | `f3e7fc4718e3f09dda568b57100095e0ce58633bcabbed8667ce3f8fbaa4229f` | 398,830 |

Ports built from these files: `net/py-ldap3`.

Packages: py313-ldap3 2.9.1_1. In the OPNsense 26.7 nano image: py313-ldap3 2.9.1_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
