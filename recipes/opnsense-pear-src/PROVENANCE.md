# opnsense-pear-src: provenance

The upstream source files of `devel/pear` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/pear) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PEAR/Archive_Tar-1.6.0.tgz` | `f856095f64bb3ffa44f870202ffca8f4e6eceef3cb74674f12be3362faafa7d3` | 22,303 |
| `PEAR/Console_Getopt-1.4.3.tgz` | `54bdfb7c2c958cbd7e1e8f1b964b95c3bfbf3b2779052523011b4ee49d7dfacd` | 5,789 |
| `PEAR/PEAR-1.10.18.tgz` | `276db000b4e0a9388c7f5168522174bae4144c8c411a71d480b82ec25ee3bc8b` | 294,251 |
| `PEAR/Structures_Graph-1.2.0.tgz` | `d8d8996c5d3c68119c00b0724fe20f46ae0aa7795aa71d94e6b0622315e6a9e9` | 12,507 |
| `PEAR/XML_Util-1.4.5.tgz` | `e0f8736cb47ce9dd32814de45425ff03ad55a72ba8bb757e42c456f861feedf6` | 19,191 |
| `PEAR/go-pear` | `8b5b760571cf36806507a4e6a5f09b26f4b78ebb606d2a3bfc51447871282739` | 88,959 |

Ports built from these files: `devel/pear`.

Packages: php85-pear 1.10.18. In the OPNsense 26.7 nano image: php85-pear 1.10.18.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
