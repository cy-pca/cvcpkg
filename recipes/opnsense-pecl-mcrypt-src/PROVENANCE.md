# opnsense-pecl-mcrypt-src: provenance

The upstream source files of `security/pecl-mcrypt` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/pecl-mcrypt) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PECL/mcrypt-1.0.7.tgz` | `12ea2fbbf2e2efbe790a12121f77bf096c8b84cef81d0216bec00d56e5badef4` | 27,060 |

Ports built from these files: `security/pecl-mcrypt`.

Packages: php85-pecl-mcrypt 1.0.7. In the OPNsense 26.7 nano image: php85-pecl-mcrypt 1.0.7.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
