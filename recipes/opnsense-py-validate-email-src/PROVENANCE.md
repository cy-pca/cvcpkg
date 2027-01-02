# opnsense-py-validate-email-src: provenance

The upstream source files of `mail/py-validate_email` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/mail/py-validate_email) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `validate_email-1.3.tar.gz` | `784719dc5f780be319cdd185dc85dd93afebdb6ebb943811bc4c7c5f9c72aeaf` | 4,694 |

Ports built from these files: `mail/py-validate_email`.

Packages: py313-validate_email 1.3_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
