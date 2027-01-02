# opnsense-py-traitlets-src: provenance

The upstream source files of `devel/py-traitlets` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-traitlets) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `traitlets-5.14.3.tar.gz` | `9ed0579d3502c94b4b3732ac120375cda96f923114522847de4b3bb98b96b6b7` | 161,621 |

Ports built from these files: `devel/py-traitlets`.

Packages: py313-traitlets 5.14.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
