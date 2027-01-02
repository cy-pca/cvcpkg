# opnsense-py-py3dns-src: provenance

The upstream source files of `dns/py-py3dns` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/py-py3dns) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `py3dns-4.0.2.tar.gz` | `98652e80ecec143c60f78f0e6b341631ca9a7560edd8dddfc864c02902618a39` | 33,982 |

Ports built from these files: `dns/py-py3dns`.

Packages: py313-py3dns 4.0.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
