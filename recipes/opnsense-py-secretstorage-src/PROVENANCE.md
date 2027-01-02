# opnsense-py-secretstorage-src: provenance

The upstream source files of `security/py-SecretStorage` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-SecretStorage) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `SecretStorage-3.3.3.tar.gz` | `2403533ef369eca6d2ba81718576c5e0f564d5cca1b58f73a8b23e7d4eeebd77` | 19,739 |

Ports built from these files: `security/py-SecretStorage`.

Packages: py313-SecretStorage 3.3.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
