# opnsense-phpseclib-src: provenance

The upstream source files of `opnsense/phpseclib` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/phpseclib) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `paragonie-constant_time_encoding-v2.6.3_GH0.tar.gz` | `62a8f7ca5ddea243551062b02a7485ff0253619c4487d2404a429bc48cd6dc1e` | 8,500 |
| `phpseclib-phpseclib-3.0.55_GH0.tar.gz` | `153bfae7df887dba7c2dfc9e2e6985a6bc81cc2161a750a3c3aa4b2f15a217f4` | 395,185 |

Ports built from these files: `opnsense/phpseclib`.

Packages: php85-phpseclib 3.0.55. In the OPNsense 26.7 nano image: php85-phpseclib 3.0.55.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
