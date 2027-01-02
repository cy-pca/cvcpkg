# opnsense-py-watchdog-src: provenance

The upstream source files of `devel/py-watchdog` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-watchdog) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `watchdog-6.0.0.tar.gz` | `9ddf7c82fda3ae8e24decda1338ede66e1c99883db93711d8fb941eaa2d8c282` | 131,220 |

Ports built from these files: `devel/py-watchdog`.

Packages: py313-watchdog 6.0.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
