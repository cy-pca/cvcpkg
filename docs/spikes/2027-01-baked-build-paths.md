# Spike: build paths compiled into published packages (January 2027)

**Verdict: 98 of the 534 newest linux x86_64 release bundles on cvcpkg.org have a build
directory compiled in as a string that the new pack gate refuses. 11 are critical: a local
user can get code run, or security configuration read, by creating a directory under `/tmp`.**

A recipe that configures with `--prefix="$CVC_INSTALL_DIR"` compiles the job's scratch install dir,
`/tmp/cvcpkg-builder/cvcpkg-job-<name>-<id>/cvcpkg-<name>-<id>/install`, into every sysconfdir,
datadir, libexecdir, plugin dir and default search path the program has. The bundle is then installed
somewhere else, and nothing checked that string. `/tmp` is world-writable, and on a consumer machine
`/tmp/cvcpkg-builder` does not exist. Any local user can create it and put in it the config file a
program reads, the helper it runs or the module it `dlopen()`s. The known case is openssh
10.4.1+cvc.1: ssh reads `ssh_config`, and sshd reads `sshd_config` and its host keys and runs
`libexec/sshd-session`, from that path. The recipe fix for it is openssh cvc.3 on branch
`recipes/carp-lab-container-tools`.

The pack-time relocation gate (`check_relocatable`) only judges loader paths (RUNPATH, NEEDED). This
spike adds `check_baked_paths` beside it (`src/cvcpkg/baked_paths.py`). It fails a pack when a staged
file holds one of the build's directories, or any cvcpkg scratch dir name, in data a program can read.

## Contents

- [How it was surveyed](#how-it-was-surveyed)
- [Severity](#severity)
- [Findings](#findings)
- [Programs that load libraries from /tmp today](#programs-that-load-libraries-from-tmp-today)
- [How to fix a recipe](#how-to-fix-a-recipe)
- [The gate](#the-gate)
- [Not covered](#not-covered)
- [Recipe fixes, in order](#recipe-fixes-in-order)

## How it was surveyed

- **What:** cvcpkg.org's catalog (revision 15819, fetched 2027-01-01). For every name, the newest
  non-yanked linux x86_64 `release` bundle (shared, or static when no shared one exists): 534
  bundles, 10.6 GB. Other platforms and older versions were not read (see [Not covered](#not-covered)).
- **First pass** ([`scan_tar.py`](2027-01-baked-build-paths/scan_tar.py),
  [`sweep.sh`](2027-01-baked-build-paths/sweep.sh)). Every bundle was streamed from the server through
  `zstd -dc` without unpacking it. Every file was searched for a cvcpkg scratch-dir component
  (`/tmp/cvcpkg-builder/`, `cvcpkg-job-*`, `cvcpkg-<name>-<8 chars>`) and for CI workspace roots. 378
  bundles had at least one match, mostly in debug info and compiled-in source file names.
- **Second pass** ([`gate_tar.py`](2027-01-baked-build-paths/gate_tar.py),
  [`gate_sweep.sh`](2027-01-baked-build-paths/gate_sweep.sh)). The gate's own per-file scan
  (`cvcpkg.baked_paths.scan_file`, with no exact build dirs, since the original jobs' dirs are gone) was
  run over each matching file of those 378 bundles. The gate would refuse 98 of them. The full list of
  paths is [`findings-linux-x86_64.tsv`](2027-01-baked-build-paths/findings-linux-x86_64.tsv) (package,
  version, category, number of files, an example file, the path).
- **Runtime check** ([`trace.sh`](2027-01-baked-build-paths/trace.sh)). The suspect packages were
  installed with `cvcpkg install` (CLI 2.5.21) into a scratch prefix on prettyhatemachine. Their
  programs were run under `strace -f -e trace=%file,execve,connect`, and every path they tried under
  `/tmp/cvcpkg-builder` was listed. Nothing was created there. "R" in the table marks a package checked
  this way, "S" one judged from its strings and recipe.
- **Classification:** what the path is for (the first directory under the install dir: `etc` config,
  `bin`/`sbin`/`libexec` executables, `lib` libraries and modules, `var` state, `share` data), what
  reads it, and whether the string is a default the program actually uses or a fallback behind a
  relocation the recipe already does.

## Severity

- **critical:** code execution, or security configuration read, in a daemon or a library many programs
  load. Examples: a module dir that is `dlopen()`ed, a helper that is `exec()`ed, a RUNPATH into `/tmp`,
  `sshd_config`, `krb5.conf`, an ImageMagick `delegates.xml`.
- **high:** the same in a tool a user runs, or config read by a widely used library (fontconfig,
  pkg-config's search path, the libxml2 catalog).
- **medium:** data a parser reads from there: message catalogs (translated printf formats), m4
  skeletons and macros in build tools, terminfo, X11 locale and app-defaults, dictionaries.
- **low:** a compiled-in fallback behind a relocation that works (the runtime check found no lookup),
  or a relocation bug with no planting risk: `.pc`/`-config`/libtool `prefix=`, paths under
  `/home/joe/cvcpkg-work`, which other users cannot create.
- **harmless:** the path is only ever printed: a configure line, `numpy.show_config()`, a `.settings`
  report, an install log. These need a reviewed `package.baked_path_allow` entry to pass the gate.

Eleven bundles were built in `/home/joe/cvcpkg-work` rather than `/tmp/cvcpkg-builder` (gettext, iconv,
libadwaita, swig, wayland, emsdk, gmp, gnutls, gsl, mpfr, pymupdf-cp313). Their paths are relocation
bugs only, unless a consumer machine has a user who can write `/home/joe`.

## Findings

Severity, then name. "Files" counts the bundle's files the gate refuses.

| Severity | Package (latest, linux x86_64) | Files | What a local user can plant | Evidence |
|---|---|---|---|---|
| critical | ariadne-conference 0.1.0+cvc.1 | 38 | its bundled libMagickCore (as imagemagick), libX11, libXcursor and libaspell copies | S |
| critical | glib 2.80.5+cvc.6 | 15 | GIO modules (dlopen) from lib/gio/modules in every GIO program; libexec/gio-launch-desktop; charset.alias; glib20.mo | R (gio) |
| critical | imagemagick 7.1.2+cvc.26 | 8 | delegates.xml (shell command templates), policy.xml, configure/log/locale.xml; coder module dir | R (magick -list delegate/configure) |
| critical | jack 1.9.22+cvc.3 | 2 | driver modules (dlopen) from lib/jack; libjack autostarts bin/jackd from that path | S |
| critical | krb5 1.21.3+cvc.3 | 11 | libkrb5 and friends via a /tmp RUNPATH in all 24 programs (krb5kdc, kadmind, kinit, ...); plugin dirs lib/krb5/plugins/*; GSS mech config etc/gss/mech; krb5.conf, kdc.conf, kadm5.acl, the KDC database | R (klist) |
| critical | libpulse 17.0+cvc.3 | 5 | libpulsecommon via a /tmp RUNPATH in pacat/pactl; client.conf (names the daemon binary it autospawns), bin/pulseaudio, the native socket path | R (pactl) |
| critical | mariadb-connector-c 3.4.8+cvc.4 | 4 | client authentication plugins (dlopen) from lib/mariadb/plugin | S |
| critical | mariadb-server 11.4.13+cvc.1 | 39 | client plugins from lib/mysql/plugin in every client tool; the server's basedir, share/mariadb and my.cnf unless --basedir/--no-defaults | S |
| critical | mesa 25.3.6+cvc.2 | 5 | GBM backends (dlopen) from lib/gbm; etc/drirc | S |
| critical | nginx 1.30.5+cvc.1 | 1 | libcrypt/libssl via a RUNPATH into the build's deps prefix; NGX_PREFIX is install/, so conf/nginx.conf, logs and the pid file resolve there without -p/-c (nginx runs as root) | R (nginx -t) |
| critical | openssh 10.4.1+cvc.1 | 13 | ssh_config/sshd_config, host keys, moduli; sshd runs libexec/sshd-session, ssh runs its helpers; the session PATH ends in install/bin | S (fix in progress, cvc.3) |
| high | cairo 1.18.2+cvc.3 | 1 | bin/cairo-trace LD_PRELOADs lib/cairo/libcairo-trace.so from the install dir | S |
| high | fontconfig 2.15.0+cvc.6 | 1 | font configuration (etc/fonts/local.conf, conf.avail) read by every program that renders text; its cache dir | R (fc-list) |
| high | gdk-pixbuf 2.42.12+cvc.2 | 4 | share/thumbnailers/*.thumbnailer: Exec=/tmp/.../bin/gdk-pixbuf-thumbnailer, run by file managers; loaders resolve relative to the library | R (thumbnailer: no lookups) |
| high | gstreamer 1.24.13+cvc.5 | 21 | libgstnet runs libexec/gstreamer-1.0/gst-ptp-helper; locale; the plugin path is relocated | R (gst-inspect: no plugin lookups) |
| high | gtk4 4.16.7+cvc.4 | 4 | etc (settings.ini), lib (module dirs), share | S |
| high | libtasn1 4.20.0+cvc.1 | 1 | libtasn1 via a /tmp RUNPATH in asn1Coding/asn1Decoding/asn1Parser; .la | R (asn1Coding) |
| high | libxml2 2.12.9+cvc.6 | 1 | the default XML catalog (etc/xml/catalog), consulted when resolving external DTDs and entities | S |
| high | openssl 3.4.1+cvc.14 | 3 | bin/c_rehash puts install/bin first on PATH and runs the openssl it finds there (c_rehash is often run as root over a CA dir); libcrypto's compiled-in MODULESDIR/ENGINESDIR, which a static libcrypto uses (the shared one uses the dirs beside itself) | R (no provider lookups, shared); S (c_rehash) |
| high | pkg-config 3.0.4+cvc.3 | 6 | the default .pc search path (lib/pkgconfig, share/pkgconfig): a planted .pc injects flags into any build | R (pkg-config, pkgconf) |
| high | shiboken6 6.8.2+cvc.1 | 2 | a /tmp RUNPATH in bin/shiboken6 (also in the -cp311/-cp312/-cp313 columns); deps paths in its .pc and CMake targets | S |
| medium | aspell 0.60.8+cvc.4 | 11 | dictionary and filter dir lib/aspell-0.60 | S |
| medium | audio-cpp 0.9.8+cvc.1 | 2 | espeak-ng data dir compiled in from a local build's /tmp/cvcpkg-audio-cpp-* tree | S |
| medium | audio-cpp-cuda 0.9.8+cvc.1 | 2 | as audio-cpp | S |
| medium | autoconf 2.72+cvc.3 | 8 | m4 libraries (share/autoconf), autom4te, and the deps prefix's perl and m4 | S |
| medium | bison 3.8.2+cvc.6 | 2 | m4 skeletons (share/bison) and locale; a skeleton can run commands through m4 | S |
| medium | eiskaltdcpp 2.6.4+cvc.1 | 2 | data, translations and client resources (share/eiskaltdcpp) | S |
| medium | eiskaltdcpp-qt 2.6.4+cvc.1 | 1 | as eiskaltdcpp | S |
| medium | gfortran 11.4.0+cvc.2 | 21 | GCC's fallback component and include dirs (the driver finds its own relative to itself first) | S |
| medium | libtool 2.5.4+cvc.3 | 2 | libtoolize's share/libtool and share/aclocal | S |
| medium | libx11 1.8.13+cvc.3 | 15 | XLOCALEDIR (Compose, locale DB), XErrorDB, XKeysymDB, Xcms.txt | S |
| medium | libxt 1.3.1+cvc.2 | 1 | app-defaults search path (etc/X11, share/X11) | S |
| medium | llvm 22.1.8+cvc.4 | 2 | LLVMConfig.cmake's LLVM_DEFAULT_EXTERNAL_LIT is the build tree's bin/llvm-lit; llvm-config prints the build and source trees | S |
| medium | llvm18 18.1.8+cvc.4 | 2 | as llvm | S |
| medium | llvm20 20.1.8+cvc.5 | 2 | as llvm | S |
| medium | make 4.4.1+cvc.2 | 1 | default include dir (a missing `include` is looked for there) and lib dir | S |
| medium | ncurses 6.5+cvc.4 | 286 | terminfo search dir share/terminfo (entries can name init programs and files) | R (tput stats it) |
| medium | opencolorio 2.5.0+cvc.1 | 1 | share/ocio/setup_ocio.sh puts install/bin and install/lib on PATH and LD_LIBRARY_PATH when sourced | S |
| medium | qt6 6.8.2+cvc.9 | 20 | qt-cmake/qt-cmake-create run the deps prefix's bin/cmake; .prl and CMake files name the deps prefix and source tree | S |
| medium | xz 5.6.4+cvc.7 | 2 | message catalogs (share/locale) | S |
| low | alsa-lib 1.2.16+cvc.4 | 1 | compiled-in config and plugin dirs behind relocatable-*.patch | R (aplay -L: no lookups) |
| low | bfs-shell 1.0.0-beta.5+cvc.2 | 1 | a build-tree path in libroot_build.so (generated attributes dir) | S |
| low | ffmpeg-cli 7.1.2+cvc.2 | 2 | preset dir share/ffmpeg (FFMPEG_DATADIR); the rest is the printed configure line | S |
| low | gettext 1.0+cvc.7 | 36 | message catalogs and scripts' prefix (built in /home/joe/cvcpkg-work; gettext -d found no compiled-in path) | R (gettext: no lookups) |
| low | iconv 1.17+cvc.7 | 1 | message catalogs (built in /home/joe/cvcpkg-work) | S |
| low | libadwaita 1.6.10+cvc.1 | 1 | message catalogs (built in /home/joe/cvcpkg-work) | S |
| low | libpq 18.4+cvc.11 | 43 | PostgreSQL's compiled-in dirs, used by make_relative_path to find paths relative to the program | S |
| low | libxcursor 1.2.3+cvc.1 | 1 | cursor theme dirs (share/icons, share/pixmaps) | S |
| low | mstflint 4.38.1+cvc.2 | 4 | compiled-in share/mstflint behind the /proc/self/exe lookup | R (mstconfig: no lookups) |
| low | pango 1.54.0+cvc.2 | 1 | etc/pango and lib/pango, unused since pango 1.44 | S |
| low | perl 5.40.2+cvc.5 | 29 | each script's `eval 'exec .../install/bin/perl -S $0'` line, used only when the script is run by sh; Config is userelocatableinc | S |
| low | pipewire 1.2.7+cvc.7 | 4 | compiled-in module/config dirs behind relocatable-dirs.patch | R (pw-cli: no lookups) |
| low | postgresql-client 18.4+cvc.3 | 4 | prefix= in .pc files | S |
| low | postgresql-server 18.4+cvc.4 | 5 | prefix= in .pc files; pgxs Makefile.global names the build tree | S |
| low | python311 3.11.13+cvc.17 | 11 | libpython's PREFIX fallback (getpath uses it only when no landmark is found), sysconfigdata, python-config, .pc | S |
| low | python312 3.12.10+cvc.26 | 11 | as python311 | S |
| low | python313 3.13.3+cvc.14 | 11 | as python311 | S |
| low | python313t 3.13.3+cvc.16 | 11 | as python311 | S |
| low | python314 3.14.11+cvc.2 | 13 | as python311 | S |
| low | swig 4.4.1+cvc.6 | 1 | SWIG library dir share/swig (built in /home/joe/cvcpkg-work) | S |
| low | wayland 1.23.1+cvc.5 | 1 | libwayland-cursor's theme dir (built in /home/joe/cvcpkg-work) | S |
| low | xcb-util-cursor 0.1.6+cvc.2 | 1 | cursor theme dirs | S |
| low (.la only) | curl 8.13.0+cvc.10 | 1 | libdir and -L dirs in libtool archives | S |
| low (.la only) | flex 2.6.4+cvc.2 | 1 | libdir and -L dirs in libtool archives | S |
| low (.la only) | gmp 6.3.0+cvc.14 | 2 | libdir and -L dirs in libtool archives Paths under `/home/joe/cvcpkg-work` (not plantable by other users). | S |
| low (.la only) | gnutls 3.8.9+cvc.1 | 1 | libdir and -L dirs in libtool archives Paths under `/home/joe/cvcpkg-work` (not plantable by other users). | S |
| low (.la only) | gsl 2.8+cvc.8 | 2 | libdir and -L dirs in libtool archives Paths under `/home/joe/cvcpkg-work` (not plantable by other users). | S |
| low (.la only) | idn2 2.3.7+cvc.5 | 1 | libdir and -L dirs in libtool archives | S |
| low (.la only) | libffi 3.7.1+cvc.7 | 1 | libdir and -L dirs in libtool archives | S |
| low (.la only) | libmp3lame 3.100+cvc.3 | 1 | libdir and -L dirs in libtool archives | S |
| low (.la only) | libopus 1.6.1+cvc.9 | 1 | libdir and -L dirs in libtool archives | S |
| low (.la only) | mpfr 4.2.1+cvc.9 | 1 | libdir and -L dirs in libtool archives Paths under `/home/joe/cvcpkg-work` (not plantable by other users). | S |
| low (.la only) | nfft3 3.5.3+cvc.4 | 2 | libdir and -L dirs in libtool archives | S |
| harmless | contourpy-cp312 1.3.1+cvc.6 | 1 | contourpy/util/_build_config.py | S |
| harmless | contourpy-cp313 1.3.1+cvc.6 | 1 | contourpy/util/_build_config.py | S |
| harmless | emsdk 5.0.7+cvc.2 | 1 | emscripten's cache/sanity.txt (built in /home/joe/cvcpkg-work) | S |
| harmless | ffmpeg 7.1.2+cvc.4 | 8 | avcodec_configuration()'s configure line | S |
| harmless | ffmpeg-lgpl 7.1.2+cvc.4 | 7 | avcodec_configuration()'s configure line | S |
| harmless | hdf5 1.14.4+cvc.4 | 3 | libhdf5.settings and H5build_settings (H5get_libversion's build report) | S |
| harmless | libvpx 1.15.0+cvc.2 | 1 | vpx_codec_build_config()'s configure line | S |
| harmless | netcdf 4.9.2+cvc.3 | 1 | libnetcdf.settings | S |
| harmless | numpy-cp311 2.4.6+cvc.5 | 2 | numpy/__config__.py (show_config report) | S |
| harmless | numpy-cp312 2.4.6+cvc.6 | 2 | numpy/__config__.py | S |
| harmless | numpy-cp313 2.4.6+cvc.4 | 2 | numpy/__config__.py | S |
| harmless | numpy-cp313t 2.4.6+cvc.3 | 2 | numpy/__config__.py | S |
| harmless | pymupdf-cp311 1.28.2+cvc.1 | 2 | pymupdf/_build.py | S |
| harmless | pymupdf-cp312 1.28.2+cvc.1 | 2 | pymupdf/_build.py | S |
| harmless | pymupdf-cp313 1.28.2+cvc.1 | 2 | pymupdf/_build.py Paths under `/home/joe/cvcpkg-work` (not plantable by other users). | S |
| harmless | rust 1.90.0+cvc.2 | 11 | lib/rustlib/install.log and manifest-* (rust-installer records of what it installed) | S |
| harmless | scipy-cp311 1.17.1+cvc.1 | 2 | scipy/__config__.py (show_config report) | S |
| harmless | scipy-cp312 1.17.1+cvc.1 | 2 | scipy/__config__.py | S |
| harmless | scipy-cp313 1.17.1+cvc.1 | 2 | scipy/__config__.py | S |
| harmless | scipy-cp313t 1.17.1+cvc.1 | 2 | scipy/__config__.py | S |
| harmless | texlive 2025+cvc.1 | 2 | the input file names a dumped .fmt/.base records | S |
| harmless | vtk 9.5.0+cvc.8 | 117 | source file names in the libraries' .rodata, cut at the extension | S |
| harmless | vtk-python-cp311 9.5.0+cvc.4 | 13 | as vtk | S |
| harmless | vtk-python-cp312 9.5.0+cvc.11 | 13 | as vtk | S |
| harmless | vtk-python-cp313 9.5.0+cvc.4 | 13 | as vtk | S |

## Programs that load libraries from /tmp today

Thirty-four programs in eight bundles have a RUNPATH into a build directory. The loader searches it
first, so a library planted there runs in the program. The existing linkage gate refuses all of them
since cy-pca/cvcpkg#143 (2026-10-10); they were packed by builders on older clients and are still the
newest published revisions. A rebuild fixes these, or fails on the linkage gate until the recipe is
fixed. The runtime check confirmed the lookup for klist, pactl, asn1Coding and nginx:

| Bundle | Programs |
|---|---|
| krb5 1.21.3+cvc.3 | all 24: kinit, klist, kadmin, kpasswd, ksu, kvno, ..., sbin/krb5kdc, kadmind, kpropd, kdb5_util |
| nginx 1.30.5+cvc.1 | bin/nginx (RUNPATH into the build's deps prefix only; from an installed prefix it also fails to start, taking the host's older libssl) |
| libpulse 17.0+cvc.3 | bin/pacat, bin/pactl |
| libtasn1 4.20.0+cvc.1 | bin/asn1Coding, asn1Decoding, asn1Parser |
| shiboken6 6.8.2+cvc.1, shiboken6-cp311/-cp312/-cp313 | bin/shiboken6 |

## How to fix a recipe

The fixes already in the tree follow three patterns:

1. **System directories for configuration and state.** Use `--sysconfdir=/etc` and
   `--localstatedir=/var` (or the meson and CMake equivalents), and install through `DESTDIR` so nothing
   lands outside the install dir. Examples: libpq cvc.9 (`/etc/postgresql`, `/usr/share/locale`),
   pipewire's `--sysconfdir=/etc`, openssh cvc.3 (`/etc/ssh`). Root owns these directories on every
   distribution. This suits anything a site configures: krb5.conf, fonts.conf, nginx.conf, my.cnf,
   drirc, policy.xml.
2. **Found relative to the running library or program.** For modules, helpers and data the package
   ships itself. Examples: openssl's `modules-dir-beside-libcrypto.patch`, alsa-lib's
   `relocatable-plugin-and-ucm-dirs.patch`, pipewire's `cvc-relocate.h`, ncurses'
   `terminfo-relative-to-library.patch`, mstflint's `/proc/self/exe` lookup. The compiled-in value
   stays as the fallback, so configure it to a system path too (pattern 1). Otherwise the fallback is
   still a `/tmp` path and the gate still refuses the bundle. This suits the GIO, GBM, krb5, JACK,
   MariaDB and ImageMagick module dirs, gio-launch-desktop and gst-ptp-helper.
3. **Delete what only serves the build.** Libtool archives:
   `find "$CVC_INSTALL_DIR" -name '*.la' -delete`, as 41 recipes already do. Generated setup scripts
   that name the build.

Message catalogs (`share/locale`) need a choice per recipe: `/usr/share/locale` (libpq's choice, which
loses the bundle's own translations), or a relative lookup through gettext's relocatable support.

## The gate

`check_baked_paths` (`src/cvcpkg/builder.py`) runs in `stage_bundle` right after `check_relocatable`,
on the staged copy, before the manifest and recipe are added. `cvcpkg.baked_paths.audit_tree` reads
every regular file outside the top-level `src/` and matches two things:

- **This build's directories:** the install dir, the deps, build-tool and host-tool prefixes, the work
  dir and TMPDIR. It also matches their resolved forms and, for a Windows path, both separators and
  the doubled-backslash spelling of a C or JSON string.
- **cvcpkg's scratch-dir names** wherever they appear (`/tmp/cvcpkg-builder/`, `cvcpkg-job-*`,
  `cvcpkg-<name>-<8 chars>`). This catches a tree the build cache restored from another job, and a
  dependency's job dir that reached the bundle.

`pack --from-prefix` packs the caller's own prefix, so it looks for the scratch-dir names only.

Only what a running program can see counts. These are exempt by structure, with counts from the 378
bundles:

| Exempt | Matches | Why |
|---|---|---|
| compiled-in source file names | 72,560 | a path ending in a source suffix (`.c`, `.h`, `.rs`, `.py`, ...) in object code or a `.pyc`: `__FILE__` in an assert, a Rust panic location, `co_filename`. Rust and VTK literals that run into the next string are recognised by the multi-letter suffixes only, so `loaders.cache` still counts |
| debug info | 18,483 | ELF sections without `SHF_ALLOC`, Mach-O `__DWARF`/`__LINKEDIT`, PE/COFF discardable sections, wasm custom sections |
| ELF `.dynstr` | 979 | the loader paths there are the linkage gate's to judge; the rest is patchelf's dead copy of an old RUNPATH |
| `.strtab`, `.symtab` | 531 | symbol names |
| CUDA device code | 233 | `.nv_fatbin`: line info for GPU code |
| PE CodeView record | 0 (no Windows bundle was read) | a DLL's PDB path |

Static archives are judged member by member. Object files without section headers count whole.
[`HARMLESS_FILES`](../../src/cvcpkg/baked_paths.py) lists the files reviewed as harmless for every
recipe: pip's `direct_url.json`, `share/doc`, `share/man`, `share/info`, `share/gtk-doc`, `*.pdb` and
Perl's `.packlist`. A recipe can list more in `package.baked_path_allow`. Each entry is a glob and a
reason, and the schema requires the reason.

**What merging it means:** every bundle in the table above except the harmless ones fails its next
pack until its recipe is fixed, or, for a harmless file, until the recipe lists it in
`package.baked_path_allow`. That is 73 packages on linux x86_64, and an unknown number elsewhere.

## Not covered

- **Other platforms.** macOS, Windows, the BSDs, Haiku, wasm and linux arm64 were not read. The same
  recipes are likely affected there; Windows paths (`C:/cvb/...`) are plantable only where users can
  write that directory. The gate applies to every platform on the next pack. It does not read UTF-16
  strings, so a Windows path stored only as UTF-16 is missed.
- **Older versions and `any` bundles.** Only the newest linux x86_64 revision of each name was read.
  A pinned older revision (for example openssh 10.4p1+cvc.1) can have the same paths. The 2,009
  noarch bundles (crates, pure-Python columns) were not read.
- **The runtime check** covered 20 program runs (mesa's eglinfo is not in the bundle, so GBM was not run). The other severities are judged from the strings and
  upstream's documented lookup order, and say so in the table.

## Recipe fixes, in order

Each fix bumps `cvc_revision`. Publishing the rebuilt bundles, and yanking the affected revisions,
waits for Joe.

1. **openssh**: cvc.3 on `recipes/carp-lab-container-tools` (in progress elsewhere).
2. **krb5**: fix the RUNPATH; `--sysconfdir=/etc --localstatedir=/var`; resolve the plugin dir
   relative to libkrb5. This is a KDC, kadmind and every GSSAPI client.
3. **glib**: resolve the GIO module dir, gio-launch-desktop and charset.alias relative to libgio;
   `--localstatedir=/var`. Every GIO, GTK and GStreamer program loads these.
4. **imagemagick** (and ariadne-conference, which bundles its libMagickCore): system config dir,
   relative module and config dirs.
5. **nginx**: an `$ORIGIN` RUNPATH; `--prefix` and `--conf-path` at system paths, or relative ones.
6. **mariadb-connector-c**, **mariadb-server**: a plugin dir relative to the library; `/etc/mysql`.
7. **libpulse**: an `$ORIGIN` RUNPATH; `/etc/pulse`; `/run`.
8. **jack**, **mesa** (GBM backends): relative module dirs.
9. **high:** openssl (`c_rehash`'s prefix and the compiled-in module dirs: cvc.15), libtasn1 and
   shiboken6 (RUNPATH; a rebuild may be enough), fontconfig (`/etc/fonts`),
   pkg-config (a default search path relative to the program), libxml2 (`/etc/xml/catalog`), gtk4,
   gstreamer (gst-ptp-helper), gdk-pixbuf (the `.thumbnailer` Exec line), cairo (cairo-trace).
10. **medium and low**, then allow-list entries for the harmless files, as each recipe is next
    rebuilt.
