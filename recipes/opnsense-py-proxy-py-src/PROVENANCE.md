# opnsense-py-proxy-py-src: provenance

The upstream source files of `www/py-proxy.py` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-proxy.py) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `proxy_py-2.4.10.tar.gz` | `41b9e9d3aae6f80e2304d3726e8e9c583a510d8de224eada53d115f48a63a9ce` | 326,541 |

Ports built from these files: `www/py-proxy.py`.

Packages: py313-proxy.py 2.4.10. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
