# opnsense-py-pip-src: provenance

The upstream source files of `devel/py-pip` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pip) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pip/pypa-pip-23.3.2_GH0.tar.gz` | `0e534d5c6dba159f0a4e64d55ef4d130222bcb4ac25f62275017eacbfa10a1d5` | 9,397,451 |
| `pip/setuptools-67.6.0-py3-none-any.whl` | `b78aaa36f6b90a074c1fa651168723acbf45d14cb1196b6f02c0fd07f17623b2` | 1,089,190 |
| `pip/wheel-0.40.0-py3-none-any.whl` | `d236b20e7cb522daf2390fa84c55eea81c5c30190f90f29ae2ca1ad8355bf247` | 64,545 |

Ports built from these files: `devel/py-pip`.

Packages: py313-pip 23.3.2_4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
