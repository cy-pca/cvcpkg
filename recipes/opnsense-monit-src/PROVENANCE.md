# opnsense-monit-src: provenance

The upstream source files of `sysutils/monit` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/monit) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `monit-5.35.2.tar.gz` | `4dfef54329e63d9772a9e1c36ac99bc41173b79963dc0d8235f2c32f4b9e078f` | 1,526,704 |

Ports built from these files: `sysutils/monit`.

Packages: monit 5.35.2. In the OPNsense 26.7 nano image: monit 5.35.2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
