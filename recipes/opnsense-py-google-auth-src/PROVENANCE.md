# opnsense-py-google-auth-src: provenance

The upstream source files of `security/py-google-auth` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-google-auth) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `google_auth-2.53.0.tar.gz` | `e7e6aa16f6bee7b2b264830fd04f08087a1d5a836df516251a5d15327b246c9c` | 335,844 |

Ports built from these files: `security/py-google-auth`.

Packages: py313-google-auth 2.53.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
