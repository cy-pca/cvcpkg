# opnsense-py-iniconfig-src: provenance

The upstream source files of `devel/py-iniconfig` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-iniconfig) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `iniconfig-2.3.0.tar.gz` | `c76315c77db068650d49c5b56314774a7804df16fee4402c1f19d6d15d8c4730` | 20,503 |

Ports built from these files: `devel/py-iniconfig`.

Packages: py313-iniconfig 2.3.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
