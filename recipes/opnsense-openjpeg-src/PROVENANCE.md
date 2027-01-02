# opnsense-openjpeg-src: provenance

The upstream source files of `graphics/openjpeg` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/openjpeg) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `5e258319332800f7a9937dc0b8b16b19a07dea8f.patch` | `ec1d01d2b4604e81f7e0bd5813855697fa382119d970aa801c983053f5d71698` | 1,219 |
| `7b508bb00f7fc5e7b61a6035fc4e2622d4ddff0d.patch` | `29a5d803bdb88bf4d89e1b75aaafd8b8b0d54eef9daf21a107cc4bc5fc4a958d` | 746 |
| `uclouvain-openjpeg-v2.5.4_GH0.tar.gz` | `a695fbe19c0165f295a8531b1e4e855cd94d0875d2f88ec4b61080677e27188a` | 2,157,028 |

Ports built from these files: `graphics/openjpeg`.

Packages: openjpeg 2.5.4_2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
