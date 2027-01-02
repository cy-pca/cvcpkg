# opnsense-hyperscan-src: provenance

The upstream source files of `devel/hyperscan` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/hyperscan) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `boost_1_75_0.tar.gz` | `aeb26f80e80945e82ee93e5939baebdca47b9dee80a07d3144be1e1a6a66dd6a` | 143,817,536 |
| `intel-hyperscan-v5.4.2_GH0.tar.gz` | `32b0f24b3113bbc46b6bfaa05cf7cf45840b6b59333d078cc1f624e4c40b2b99` | 1,848,851 |

Ports built from these files: `devel/hyperscan`.

Packages: hyperscan 5.4.2. In the OPNsense 26.7 nano image: hyperscan 5.4.2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
