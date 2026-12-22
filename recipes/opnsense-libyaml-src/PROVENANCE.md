# opnsense-libyaml-src: provenance

The upstream source files of `textproc/libyaml` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/libyaml) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `yaml-0.2.5.tar.gz` | `c642ae9b75fee120b2d96c712538bd2cf283228d2337df2cf2988e3c02678ef4` | 609,454 |

Ports built from these files: `textproc/libyaml`.

Packages: libyaml 0.2.5. In the OPNsense 26.7 nano image: libyaml 0.2.5.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
