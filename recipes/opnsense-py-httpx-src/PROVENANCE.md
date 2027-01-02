# opnsense-py-httpx-src: provenance

The upstream source files of `www/py-httpx` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-httpx) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `httpx-0.28.1.tar.gz` | `75e98c5f16b0f35b567856f597f06ff2270a374470a5c2392242528e3e3e42fc` | 141,406 |

Ports built from these files: `www/py-httpx`.

Packages: py313-httpx 0.28.1_2. In the OPNsense 26.7 nano image: py313-httpx 0.28.1_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
