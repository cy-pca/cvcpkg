# opnsense-openldap26-server-src: provenance

The upstream source files of `net/openldap26-server` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/openldap26-server) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `openldap-2.6.13.tgz` | `d693b49517a42efb85a1a364a310aed16a53d428d1b46c0d31ef3fba78fcb656` | 6,525,768 |

Ports built from these files: `net/openldap26-client`.

Packages: openldap26-client 2.6.13. In the OPNsense 26.7 nano image: openldap26-client 2.6.13.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
