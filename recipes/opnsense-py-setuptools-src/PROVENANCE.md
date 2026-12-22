# opnsense-py-setuptools-src: provenance

The upstream source files of `devel/py-setuptools` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-setuptools) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `python/6653e747c3815b140156249205397ef3719581ee.patch` | `fbdb0cdeee1d38829b73cadd95445815c9b5566b7e803b8bd39586f6d4afe077` | 1,262 |
| `python/setuptools-63.1.0.tar.gz` | `16923d366ced322712c71ccb97164d07472abeecd13f3a6c283f6d5d26722793` | 2,599,380 |

Ports built from these files: `devel/py-setuptools`.

Packages: py313-setuptools 63.1.0_3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
