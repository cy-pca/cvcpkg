# opnsense-py-service-identity-src: provenance

The upstream source files of `security/py-service-identity` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-service-identity) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `service_identity-24.2.0.tar.gz` | `b8683ba13f0d39c6cd5d625d2c5f65421d6d707b013b375c355751557cbe8e09` | 39,245 |

Ports built from these files: `security/py-service-identity`.

Packages: py313-service-identity 24.2.0. In the OPNsense 26.7 nano image: py313-service-identity 24.2.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
