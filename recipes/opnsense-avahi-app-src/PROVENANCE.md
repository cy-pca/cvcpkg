# opnsense-avahi-app-src: provenance

The upstream source files of `net/avahi-app` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/avahi-app) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `avahi-0.8.tar.gz` | `060309d7a333d38d951bc27598c677af1796934dbd98e1024e7ad8de798fedda` | 1,591,458 |

Ports built from these files: `net/avahi-app`.

Packages: avahi-app 0.8_6. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
