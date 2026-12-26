# opnsense-pinentry-src: provenance

The upstream source files of `security/pinentry` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/pinentry) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pinentry-1.3.2.tar.bz2` | `8e986ed88561b4da6e9efe0c54fa4ca8923035c99264df0b0464497c5fb94e9e` | 612,858 |

Ports built from these files: `security/pinentry`, `security/pinentry-curses`.

Packages: pinentry 1.3.2_2, pinentry-curses 1.3.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
