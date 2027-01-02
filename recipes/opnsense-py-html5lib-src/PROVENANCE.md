# opnsense-py-html5lib-src: provenance

The upstream source files of `www/py-html5lib` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-html5lib) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `2ba10ae9c0852318aee4dfece8cd8b49bfe48682.patch` | `8c020776667b58f2306f16861ae3821c7172b564aeacc99fdfbbcf9170f9c9da` | 2,238 |
| `b90dafff1bf342d34d539098013d0b9f318c7641.patch` | `293065ee2c2592ff2536c43dc1aabb5e2f0753b0f986d26a3075d4650a1628b7` | 1,465 |
| `html5lib-1.1.tar.gz` | `b2e5b40261e20f354d198eae92afc10d750afb487ed5e50f9c4eaf07c184146f` | 272,215 |

Ports built from these files: `www/py-html5lib`.

Packages: py313-html5lib 1.1_2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
