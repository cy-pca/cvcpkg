# opnsense-py-pexpect-src: provenance

The upstream source files of `misc/py-pexpect` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/misc/py-pexpect) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pexpect-4.9.0.tar.gz` | `ee7d41123f3c9911050ea2c2dac107568dc43b2d3b0c7557a33212c398ead30f` | 166,450 |

Ports built from these files: `misc/py-pexpect`.

Packages: py313-pexpect 4.9.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
