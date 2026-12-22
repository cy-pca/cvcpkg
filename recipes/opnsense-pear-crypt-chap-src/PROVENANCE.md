# opnsense-pear-crypt-chap-src: provenance

The upstream source files of `security/pear-Crypt_CHAP` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/pear-Crypt_CHAP) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PEAR/Crypt_CHAP-1.5.0.tgz` | `1293a59cb93cd32dbde8b0b4a4e094d7021cd88184791075a6771852e4c48da9` | 5,606 |

Ports built from these files: `security/pear-Crypt_CHAP`.

Packages: php85-pear-Crypt_CHAP 1.5.0_1. In the OPNsense 26.7 nano image: php85-pear-Crypt_CHAP 1.5.0_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
