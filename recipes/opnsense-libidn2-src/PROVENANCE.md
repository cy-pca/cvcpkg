# opnsense-libidn2-src: provenance

The upstream source files of `dns/libidn2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/libidn2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libidn2-2.3.8.tar.gz` | `f557911bf6171621e1f72ff35f5b1825bb35b52ed45325dcdee931e5d3c0787a` | 2,234,804 |

Ports built from these files: `dns/libidn2`.

Packages: libidn2 2.3.8. In the OPNsense 26.7 nano image: libidn2 2.3.8.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
