# opnsense-sdocbook-xml-src: provenance

The upstream source files of `textproc/sdocbook-xml` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/sdocbook-xml) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `docbook-simple-1.1.zip` | `6dde6419963965757167ed7c25ef437193f0992ddfd9172dfec39f31901837d3` | 34,500 |

Ports built from these files: `textproc/sdocbook-xml`.

Packages: sdocbook-xml 1.1_2,2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
