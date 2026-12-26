# opnsense-py-pyopenssl-src: provenance

The upstream source files of `security/py-pyopenssl` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-pyopenssl) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pyopenssl-26.2.0.tar.gz` | `8c6fcecd1183a7fc897548dfe388b0cdb7f37e018200d8409cf33959dbe35387` | 182,195 |

Ports built from these files: `security/py-pyopenssl`.

Packages: py313-pyopenssl 26.2.0,1. In the OPNsense 26.7 nano image: py313-pyopenssl 26.2.0,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
