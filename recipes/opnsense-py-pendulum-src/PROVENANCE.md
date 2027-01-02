# opnsense-py-pendulum-src: provenance

The upstream source files of `devel/py-pendulum` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pendulum) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pendulum-3.2.0.tar.gz` | `e80feda2d10fa3ff8b1526715f7d33dcb7e08494b3088f2c8a3ac92d4a4331ce` | 86,912 |
| `rust/crates/autocfg-1.5.0.crate` | `c08606f8c3cbf4ce6ec8e28fb0014a2c086708fe954eaa885384a6165172e7e8` | 18,729 |
| `rust/crates/cc-1.2.55.crate` | `47b26a0954ae34af09b50f0de26458fa95369a0d478d8236d3f93082b219bd29` | 93,756 |
| `rust/crates/find-msvc-tools-0.1.9.crate` | `5baebc0774151f905a1a2cc41989300b1e6fbb29aff0ceffa1064fdd3088d582` | 31,493 |
| `rust/crates/heck-0.5.0.crate` | `2304e00983f87ffb38b55b444b5e3b60a884b5d30c0fca7d82fe33449bbe55ea` | 11,517 |
| `rust/crates/indoc-2.0.7.crate` | `79cf5c93f93228cf8efb3ba362535fb11199ac548a09ce117c9b1adc3030d706` | 17,184 |
| `rust/crates/libc-0.2.180.crate` | `bcc35a38544a891a5f7c865aca548a982ccb3b8650a5b06d0fd33a10283c56fc` | 812,207 |
| `rust/crates/memoffset-0.9.1.crate` | `488016bfae457b036d996092f6cb448677611ce4449e970ceaf42695203f218a` | 9,032 |
| `rust/crates/once_cell-1.21.3.crate` | `42f5e15c9953c5e4ccceeb2e7382a716482c34515315f7b03532b8b4e8393d2d` | 34,534 |
| `rust/crates/portable-atomic-1.13.0.crate` | `f89776e4d69bb58bc6993e99ffa1d11f228b839984854c7daeb5d37f87cbe950` | 195,086 |
| `rust/crates/proc-macro2-1.0.106.crate` | `8fd00f0bb2e90d81d1044c2b32617f68fcb9fa3bb7640c23e9c748e53fb30934` | 59,765 |
| `rust/crates/pyo3-0.27.2.crate` | `ab53c047fcd1a1d2a8820fe84f05d6be69e9526be40cb03b73f86b6b03e6d87d` | 1,171,342 |
| `rust/crates/pyo3-build-config-0.27.2.crate` | `b455933107de8642b4487ed26d912c2d899dec6114884214a0b3bb3be9261ea6` | 35,564 |
| `rust/crates/pyo3-ffi-0.27.2.crate` | `1c85c9cbfaddf651b1221594209aed57e9e5cff63c4d11d1feead529b872a089` | 78,552 |
| `rust/crates/pyo3-macros-0.27.2.crate` | `0a5b10c9bf9888125d917fb4d2ca2d25c8df94c7ab5a52e13313a07e050a3b02` | 8,913 |
| `rust/crates/pyo3-macros-backend-0.27.2.crate` | `03b51720d314836e53327f5871d4c0cfb4fb37cc2c4a11cc71907a86342c40f9` | 82,513 |
| `rust/crates/python3-dll-a-0.2.14.crate` | `d381ef313ae70b4da5f95f8a4de773c6aa5cd28f73adec4b4a31df70b66780d8` | 103,489 |
| `rust/crates/quote-1.0.44.crate` | `21b2ebcf727b7760c461f091f9f0f539b77b8e87f2fd88131e7f1b433b3cece4` | 31,629 |
| `rust/crates/rustversion-1.0.22.crate` | `b39cdef0fa800fc44525c84ccb54a029961a8215f9619753635a9c0d2538d46d` | 21,096 |
| `rust/crates/shlex-1.3.0.crate` | `0fda2ff0d084019ba4d7c6f371c95d8fd75ce3524c3cb8fb653a3023f6323e64` | 18,713 |
| `rust/crates/syn-2.0.114.crate` | `d4d107df263a3013ef9b1879b0df87d706ff80f65a86ea879bd9c31f9b307c2a` | 304,636 |
| `rust/crates/target-lexicon-0.13.4.crate` | `b1dd07eb858a2067e2f3c7155d54e929265c264e6f37efe3ee7a8d1b5a1dd0ba` | 26,832 |
| `rust/crates/unicode-ident-1.0.22.crate` | `9312f7c4f6ff9069b165498234ce8be658059c6728633667c526e27dc2cf1df5` | 47,919 |
| `rust/crates/unindent-0.2.4.crate` | `7264e107f553ccae879d21fbea1d6724ac785e8c3bfc762137959b5802826ef3` | 7,422 |

Ports built from these files: `devel/py-pendulum`.

Packages: py313-pendulum 3.2.0_3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
