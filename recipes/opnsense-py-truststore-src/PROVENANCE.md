# opnsense-py-truststore-src: provenance

The upstream source files of `security/py-truststore` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-truststore) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `truststore-0.10.4.tar.gz` | `9d91bd436463ad5e4ee4aba766628dd6cd7010cf3e2461756b3303710eebc301` | 26,169 |

Ports built from these files: `security/py-truststore`.

Packages: py313-truststore 0.10.4. In the OPNsense 26.7 nano image: py313-truststore 0.10.4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
