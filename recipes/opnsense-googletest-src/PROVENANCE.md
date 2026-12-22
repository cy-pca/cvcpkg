# opnsense-googletest-src: provenance

The upstream source files of `devel/googletest` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/googletest) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `googletest-1.16.0.tar.gz` | `78c676fc63881529bf97bf9d45948d905a66833fbfa5318ea2cd7478cb98f399` | 876,245 |

Ports built from these files: `devel/googletest`.

Packages: googletest 1.16.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
