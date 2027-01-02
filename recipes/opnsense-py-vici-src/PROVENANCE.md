# opnsense-py-vici-src: provenance

The upstream source files of `security/py-vici` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-vici) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `vici-6.0.3.tar.gz` | `ec926e7a29b6ea9112fe406d1851c3c46143ac625e28089e3d4efce4eac88e56` | 13,092 |

Ports built from these files: `security/py-vici`.

Packages: py313-vici 6.0.3. In the OPNsense 26.7 nano image: py313-vici 6.0.3.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
