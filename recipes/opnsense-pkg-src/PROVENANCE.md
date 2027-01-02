# opnsense-pkg-src: provenance

The upstream source files of `ports-mgmt/pkg` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/ports-mgmt/pkg) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `523caa97c9409c4015f08db750ebc79b904ea6dd.patch` | `1aba03937154f4433e9dbeb9d639594015d365e0ce5c061895d20e474521505c` | 5,783 |
| `a54ea1a2f7d858fe6eb2976d688c251e64acf8f8.patch` | `001df2edcd19aa9183278bf38c4b5305443e35cbfae38d63ec87bc0b30d592d0` | 2,827 |
| `b93bfd925b7871a9d93b597aa90df41642064d4c.patch` | `e78e831153a3c3e86db3b39c12391d3d5bbeb55670424980c2a4736aad9269ff` | 1,574 |
| `d9e62a7b42efca6c0e1d1c0f9aa2fe763f56da85.patch` | `231b7ecf240f9adf249f4a38602876859fee9260b8f1d10e926f127de34cd1d7` | 10,522 |
| `ee697525b7d6e02ce0f62660b0a31b082514b393.patch` | `68c5d95c6e52d577d7a4b00b4cca7d4842b313c0448df5704ee84646e131d265` | 942 |
| `freebsd-pkg-2.3.1_GH0.tar.gz` | `59dc9e1dfaab9d24715738df10d845d39c0143b148eb15964e9dffe0b2447aca` | 16,448,525 |

Ports built from these files: `ports-mgmt/pkg`.

Packages: pkg 2.3.1_1. In the OPNsense 26.7 nano image: pkg 2.3.1_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
