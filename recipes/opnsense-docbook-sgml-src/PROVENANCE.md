# opnsense-docbook-sgml-src: provenance

The upstream source files of `textproc/docbook-sgml` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/docbook-sgml) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `docbk241.zip` | `dbac0694e9bcaec43cab80c755ffb02cf8f613bf785ff8506e5ed72efa76a272` | 55,653 |
| `docbk30.zip` | `ecf71cbe8ddbad7494ff520d5b4edf73a428c0b159178cb0cb619cba685e61c6` | 43,441 |
| `docbk31.zip` | `20261d2771b9a052abfa3d8fab1aa62be05791a010281c566f9073bf0e644538` | 55,952 |
| `docbk40.zip` | `dfef22f109779e4cfaafa27b6d381d975ac05eaafb5b3d4407d7043e310817bb` | 55,742 |
| `docbk41.zip` | `deaafcf0a3677692e7ad4412c0e41c1db3e9da6cdcdb3dd32b2cc1f9c97d6311` | 56,654 |
| `docbook-4.2.zip` | `67ebd2c94b342718c6865d2de60f5d4ff02d77a7e4b0d9e72a48c45f2b2635c3` | 61,830 |
| `docbook-4.3.zip` | `88f52fab7bd49b2e8f40c525014129c26a5a4b8bbd1494e00387556ec76f95ee` | 66,117 |
| `docbook-4.4.zip` | `0ac7960409b032c8e517483523ecb92af4e59196a33b3e2c5617daa22b7a8a6c` | 66,879 |
| `docbook-4.5.zip` | `8043e514e80c6c19cb146b5d37937d1305bf3abf9b0097c36df7f70f611cdf43` | 71,252 |

Ports built from these files: `textproc/docbook-sgml`.

Packages: docbook-sgml 4.5_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
