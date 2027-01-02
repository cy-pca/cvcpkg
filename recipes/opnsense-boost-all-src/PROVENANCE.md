# opnsense-boost-all-src: provenance

The upstream source files of `devel/boost-all` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/boost-all) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `boost_1_89_0.tar.bz2` | `85a33fa22621b4f314f8e85e1a5e2a9363d22e4f4992925d4bb3bc631b5a0c7a` | 154,699,732 |

Ports built from these files: `devel/boost-jam`, `devel/boost-libs`.

Packages: boost-jam 1.89.0, boost-libs 1.89.0_2. In the OPNsense 26.7 nano image: boost-libs 1.89.0_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
