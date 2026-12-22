# opnsense-ldns-src: provenance

The upstream source files of `dns/ldns` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/ldns) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ldns-1.9.2.tar.gz` | `b524fa21994b6e834200ceb8c27f1b84bda5982fe35706f058196c079db94d5d` | 1,308,193 |

Ports built from these files: `dns/ldns`.

Packages: ldns 1.9.2. In the OPNsense 26.7 nano image: ldns 1.9.2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
