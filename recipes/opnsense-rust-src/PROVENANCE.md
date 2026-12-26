# opnsense-rust-src: provenance

The upstream source files of `lang/rust` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/rust) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `rust/2026-04-16/cargo-1.95.0-x86_64-unknown-freebsd.tar.xz` | `a6a5396b37f3e07c3efdd19ff10bf745132eea9b1292272b9ef170663efb306d` | 11,140,312 |
| `rust/2026-04-16/rust-std-1.95.0-x86_64-unknown-freebsd.tar.xz` | `8a97b55ed5b9a5f98e3c543a56c64afff0ed9659a8beadf534abb0a083e9a1f5` | 24,711,212 |
| `rust/2026-04-16/rustc-1.95.0-x86_64-unknown-freebsd.tar.xz` | `0a030920c1cc218bf9f48680954d94e54bae77b5014d5c0121007a6886088e80` | 43,043,652 |
| `rust/rustc-1.96.0-src.tar.xz` | `b99ce16cdf0ecfc761b585ac84d131b46733465a02f8ecd0ff2de9713c62ee09` | 241,429,160 |

Ports built from these files: `lang/rust`.

Packages: rust 1.96.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
