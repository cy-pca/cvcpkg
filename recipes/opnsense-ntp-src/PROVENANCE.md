# opnsense-ntp-src: provenance

The upstream source files of `net/ntp` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/ntp) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ntp-4.2.8p18.tar.gz` | `cf84c5f3fb1a295284942624d823fffa634144e096cfc4f9969ac98ef5f468e5` | 7,210,799 |

Ports built from these files: `net/ntp`.

Packages: ntp 4.2.8p18_5. In the OPNsense 26.7 nano image: ntp 4.2.8p18_5.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
