# opnsense-pecl-radius-src: provenance

The upstream source files of `net/pecl-radius` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/pecl-radius) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PECL/radius-1.4.0b1.tgz` | `97dcf2e497131a20804cc508873a123012b773f42d077af398334f3caf86ee54` | 50,953 |

Ports built from these files: `net/pecl-radius`.

Packages: php85-pecl-radius 1.4.0b1_4. In the OPNsense 26.7 nano image: php85-pecl-radius 1.4.0b1_4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
