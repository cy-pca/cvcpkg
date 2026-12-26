# opnsense-docbook-xml-src: provenance

The upstream source files of `textproc/docbook-xml` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/docbook-xml) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `docbkx412.zip` | `30f0644064e0ea71751438251940b1431f46acada814a062870f486c772e7772` | 75,683 |
| `docbook-5.0.zip` | `3dcd65e1f5d9c0c891b3be204fa2bb418ce485d32310e1ca052e81d36623208e` | 835,797 |
| `docbook-xml-4.2.zip` | `acc4601e4f97a196076b7e64b368d9248b07c7abf26b34a02cca40eeebe60fa2` | 78,428 |
| `docbook-xml-4.3.zip` | `23068a94ea6fd484b004c5a73ec36a66aa47ea8f0d6b62cc1695931f5c143464` | 83,865 |
| `docbook-xml-4.4.zip` | `02f159eb88c4254d95e831c51c144b1863b216d909b5ff45743a1ce6f5273090` | 96,107 |
| `docbook-xml-4.5.zip` | `4e4e037a2b83c98c6c94818390d4bdd3f6e10f6ec62dd79188594e26190dc7b4` | 98,497 |

Ports built from these files: `textproc/docbook-xml`.

Packages: docbook-xml 5.0_3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
