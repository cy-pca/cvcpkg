# opnsense-cyrus-sasl2-src: provenance

The upstream source files of `security/cyrus-sasl2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/cyrus-sasl2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cyrus-sasl-2.1.28.tar.gz` | `7ccfc6abd01ed67c1a0924b353e526f1b766b21f42d4562ee635a8ebfc5bb38c` | 4,034,803 |

Ports built from these files: `security/cyrus-sasl2`, `security/cyrus-sasl2-gssapi`.

Packages: cyrus-sasl 2.1.28_5, cyrus-sasl-gssapi 2.1.28. In the OPNsense 26.7 nano image: cyrus-sasl 2.1.28_5, cyrus-sasl-gssapi 2.1.28.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
