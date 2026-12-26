# opnsense-phalcon-src: provenance

The upstream source files of `www/phalcon` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/phalcon) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `phalcon-cphalcon-v5.16.0_GH0.tar.gz` | `eb2cdcbc61b1e3f9846e121f3ffd7133f7d06373b75070e4bb6de69520f41b7d` | 7,414,598 |

Ports built from these files: `www/phalcon`.

Packages: php85-phalcon 5.16.0. In the OPNsense 26.7 nano image: php85-phalcon 5.16.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
