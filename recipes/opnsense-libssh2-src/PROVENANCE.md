# opnsense-libssh2-src: provenance

The upstream source files of `security/libssh2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/libssh2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `256d04b60d80bf1190e96b0ad1e91b2174d744b1.patch` | `fd4775228fe04a11532043355099fe2643993aae4fb63576620b1941f9a80645` | 2,151 |
| `5d03b4f94ac6740e0085a6acda6fc417ca6ecc83.patch` | `8bf8dd96324f5e934cba3f850a70887f769dcef255f93f13b30f354c1c5e009f` | 3,073 |
| `d4e43c7b69d10b6cfaaa53787addfd4beac7a3ce.patch` | `c9feb7d3d8c2b1619cb7bf2be2aa86830bf9f27b0ba470a192d33e510a23b3f3` | 2,684 |
| `libssh2-1.11.1.tar.xz` | `9954cb54c4f548198a7cbebad248bdc87dd64bd26185708a294b2b50771e3769` | 721,700 |

Ports built from these files: `security/libssh2`.

Packages: libssh2 1.11.1_1,3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
