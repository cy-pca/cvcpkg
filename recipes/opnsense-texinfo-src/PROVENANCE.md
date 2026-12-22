# opnsense-texinfo-src: provenance

The upstream source files of `print/texinfo` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/texinfo) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `texinfo/htmlxref.cnf-20250626` | `3ffecc1d8941daabd2eec93697a3ced02d68d84425dba6a2e693dffd67cb5cb8` | 769 |
| `texinfo/texi2dvi-20260302` | `20822333719594693b82653ba61d910f811ed2e8281d82352c7e4a34186a0399` | 52,710 |
| `texinfo/texi2pdf-20260302` | `2b3eaf7aa42ee3ee7ca2357f75c520c3c0de543d7adb7d1cb22c7a99eef46078` | 956 |
| `texinfo/texinfo-7.3.tar.xz` | `51f74eb0f51cfa9873b85264dfdd5d46e8957ec95b88f0fb762f63d9e164c72e` | 6,940,392 |
| `texinfo/texinfo.tex-20260601` | `6470a15baadf5a0a81b9b787cbc07279faf650b8f54ea0a081dd10707248bcb1` | 397,537 |

Ports built from these files: `print/texinfo`.

Packages: texinfo 7.3_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
