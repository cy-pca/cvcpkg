# opnsense-utf8proc-src: provenance

The upstream source files of `textproc/utf8proc` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/utf8proc) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `utf8proc/2.11.3/GraphemeBreakTest.txt` | `e2d134d2c52919bace503ebb6a551c1855fe1a1faec18478c78fff254a1793ec` | 126,570 |
| `utf8proc/2.11.3/NormalizationTest.txt` | `5019ffd530751a741900c849c0e010332f142a3612234639bd200b82138a87db` | 2,827,429 |
| `utf8proc/2.11.3/utf8proc-2.11.3.tar.gz` | `415189fd2c85cd6ee5ff26af500fa387de9ada1e3e316e93f7338551481d557d` | 199,424 |

Ports built from these files: `textproc/utf8proc`.

Packages: utf8proc 2.11.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
