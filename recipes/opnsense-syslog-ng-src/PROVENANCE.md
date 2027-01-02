# opnsense-syslog-ng-src: provenance

The upstream source files of `sysutils/syslog-ng` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/syslog-ng) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `syslog-ng-4.12.0.tar.gz` | `03a03d19ac203dca53c7ec79a7005c8a850665a95ff4cd0f1e7bb4c497c64d46` | 7,158,627 |

Ports built from these files: `sysutils/syslog-ng`.

Packages: syslog-ng 4.12.0. In the OPNsense 26.7 nano image: syslog-ng 4.12.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
