# opnsense-pkcs11-helper-src: provenance

The upstream source files of `security/pkcs11-helper` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/pkcs11-helper) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pkcs11-helper-1.31.0.tar.bz2` | `46f0067bccd7be2c28f88b8bca775172b9e52fb6fc1280b44ca8bb831433fef9` | 424,487 |

Ports built from these files: `security/pkcs11-helper`.

Packages: pkcs11-helper 1.31.0. In the OPNsense 26.7 nano image: pkcs11-helper 1.31.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
