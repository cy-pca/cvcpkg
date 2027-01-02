# opnsense-openssh-portable-src: provenance

The upstream source files of `security/openssh-portable` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/openssh-portable) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `openssh-10.3p1.tar.gz` | `56682a36bb92dcf4b4f016fd8ec8e74059b79a8de25c15d670d731e7d18e45f4` | 2,007,369 |

Ports built from these files: `security/openssh-portable`.

Packages: openssh-portable 10.3.p1,1. In the OPNsense 26.7 nano image: openssh-portable 10.3.p1,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
