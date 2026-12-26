# opnsense-py-hatchling-src: provenance

The upstream source files of `devel/py-hatchling` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-hatchling) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `hatchling-1.29.0.tar.gz` | `793c31816d952cee405b83488ce001c719f325d9cda69f1fc4cd750527640ea6` | 55,656 |

Ports built from these files: `devel/py-hatchling`.

Packages: py313-hatchling 1.29.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
