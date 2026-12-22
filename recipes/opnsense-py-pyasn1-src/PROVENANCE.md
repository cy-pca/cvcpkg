# opnsense-py-pyasn1-src: provenance

The upstream source files of `devel/py-pyasn1` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pyasn1) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pyasn1-0.6.0.tar.gz` | `3a35ab2c4b5ef98e17dfdec8ab074046fbda76e281c5a706ccd82328cfc8f64c` | 148,088 |

Ports built from these files: `devel/py-pyasn1`.

Packages: py313-pyasn1 0.6.0. In the OPNsense 26.7 nano image: py313-pyasn1 0.6.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
