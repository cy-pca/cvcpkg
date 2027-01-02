# opnsense-py-faker-src: provenance

The upstream source files of `devel/py-Faker` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-Faker) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `Faker-15.1.1.tar.gz` | `a741b77f484215c3aab2604100669657189548f440fcb2ed0f8b7ee21c385629` | 1,600,615 |

Ports built from these files: `devel/py-Faker`.

Packages: py313-Faker 15.1.1_2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
