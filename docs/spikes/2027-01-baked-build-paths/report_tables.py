"""Build the report's package table and the findings TSV from gate_sweep output.

python3 -I report_tables.py GATE_DIR OUT_DIR
"""

import collections
import glob
import json
import os
import sys

gate, out_dir = sys.argv[1], sys.argv[2]

# package -> (severity, what a local user can plant, how it was judged)
# R = runtime-confirmed with strace in a consumer prefix, S = static reading.
SEV = {
    "openssh": ("critical", "ssh_config/sshd_config, host keys, moduli; sshd runs libexec/sshd-session, ssh runs its helpers; the session PATH ends in install/bin", "S (fix in progress, cvc.3)"),
    "krb5": ("critical", "libkrb5 and friends via a /tmp RUNPATH in all 24 programs (krb5kdc, kadmind, kinit, ...); plugin dirs lib/krb5/plugins/*; GSS mech config etc/gss/mech; krb5.conf, kdc.conf, kadm5.acl, the KDC database", "R (klist)"),
    "glib": ("critical", "GIO modules (dlopen) from lib/gio/modules in every GIO program; libexec/gio-launch-desktop; charset.alias; glib20.mo", "R (gio)"),
    "imagemagick": ("critical", "delegates.xml (shell command templates), policy.xml, configure/log/locale.xml; coder module dir", "R (magick -list delegate/configure)"),
    "ariadne-conference": ("critical", "its bundled libMagickCore (as imagemagick), libX11, libXcursor and libaspell copies", "S"),
    "nginx": ("critical", "libcrypt/libssl via a RUNPATH into the build's deps prefix; NGX_PREFIX is install/, so conf/nginx.conf, logs and the pid file resolve there without -p/-c (nginx runs as root)", "R (nginx -t)"),
    "mariadb-connector-c": ("critical", "client authentication plugins (dlopen) from lib/mariadb/plugin", "S"),
    "mariadb-server": ("critical", "client plugins from lib/mysql/plugin in every client tool; the server's basedir, share/mariadb and my.cnf unless --basedir/--no-defaults", "S"),
    "libpulse": ("critical", "libpulsecommon via a /tmp RUNPATH in pacat/pactl; client.conf (names the daemon binary it autospawns), bin/pulseaudio, the native socket path", "R (pactl)"),
    "jack": ("critical", "driver modules (dlopen) from lib/jack; libjack autostarts bin/jackd from that path", "S"),
    "mesa": ("critical", "GBM backends (dlopen) from lib/gbm; etc/drirc", "S"),
    "libtasn1": ("high", "libtasn1 via a /tmp RUNPATH in asn1Coding/asn1Decoding/asn1Parser; .la", "R (asn1Coding)"),
    "shiboken6": ("high", "a /tmp RUNPATH in bin/shiboken6 (also in the -cp311/-cp312/-cp313 columns); deps paths in its .pc and CMake targets", "S"),
    "fontconfig": ("high", "font configuration (etc/fonts/local.conf, conf.avail) read by every program that renders text; its cache dir", "R (fc-list)"),
    "pkg-config": ("high", "the default .pc search path (lib/pkgconfig, share/pkgconfig): a planted .pc injects flags into any build", "R (pkg-config, pkgconf)"),
    "gtk4": ("high", "etc (settings.ini), lib (module dirs), share", "S"),
    "gstreamer": ("high", "libgstnet runs libexec/gstreamer-1.0/gst-ptp-helper; locale; the plugin path is relocated", "R (gst-inspect: no plugin lookups)"),
    "libxml2": ("high", "the default XML catalog (etc/xml/catalog), consulted when resolving external DTDs and entities", "S"),
    "gdk-pixbuf": ("high", "share/thumbnailers/*.thumbnailer: Exec=/tmp/.../bin/gdk-pixbuf-thumbnailer, run by file managers; loaders resolve relative to the library", "R (thumbnailer: no lookups)"),
    "cairo": ("high", "bin/cairo-trace LD_PRELOADs lib/cairo/libcairo-trace.so from the install dir", "S"),
    "bison": ("medium", "m4 skeletons (share/bison) and locale; a skeleton can run commands through m4", "S"),
    "autoconf": ("medium", "m4 libraries (share/autoconf), autom4te, and the deps prefix's perl and m4", "S"),
    "libtool": ("medium", "libtoolize's share/libtool and share/aclocal", "S"),
    "make": ("medium", "default include dir (a missing `include` is looked for there) and lib dir", "S"),
    "gfortran": ("medium", "GCC's fallback component and include dirs (the driver finds its own relative to itself first)", "S"),
    "ncurses": ("medium", "terminfo search dir share/terminfo (entries can name init programs and files)", "R (tput stats it)"),
    "qt6": ("medium", "qt-cmake/qt-cmake-create run the deps prefix's bin/cmake; .prl and CMake files name the deps prefix and source tree", "S"),
    "llvm": ("medium", "LLVMConfig.cmake's LLVM_DEFAULT_EXTERNAL_LIT is the build tree's bin/llvm-lit; llvm-config prints the build and source trees", "S"),
    "llvm18": ("medium", "as llvm", "S"),
    "llvm20": ("medium", "as llvm", "S"),
    "opencolorio": ("medium", "share/ocio/setup_ocio.sh puts install/bin and install/lib on PATH and LD_LIBRARY_PATH when sourced", "S"),
    "audio-cpp": ("medium", "espeak-ng data dir compiled in from a local build's /tmp/cvcpkg-audio-cpp-* tree", "S"),
    "audio-cpp-cuda": ("medium", "as audio-cpp", "S"),
    "swig": ("low", "SWIG library dir share/swig (built in /home/joe/cvcpkg-work)", "S"),
    "openssl": ("high", "bin/c_rehash puts install/bin first on PATH and runs the openssl it finds there (c_rehash is often run as root over a CA dir); libcrypto's compiled-in MODULESDIR/ENGINESDIR, which a static libcrypto uses (the shared one uses the dirs beside itself)", "R (no provider lookups, shared); S (c_rehash)"),
    "libx11": ("medium", "XLOCALEDIR (Compose, locale DB), XErrorDB, XKeysymDB, Xcms.txt", "S"),
    "libxt": ("medium", "app-defaults search path (etc/X11, share/X11)", "S"),
    "aspell": ("medium", "dictionary and filter dir lib/aspell-0.60", "S"),
    "eiskaltdcpp": ("medium", "data, translations and client resources (share/eiskaltdcpp)", "S"),
    "eiskaltdcpp-qt": ("medium", "as eiskaltdcpp", "S"),
    "perl": ("low", "each script's `eval 'exec .../install/bin/perl -S $0'` line, used only when the script is run by sh; Config is userelocatableinc", "S"),
    "libxcursor": ("low", "cursor theme dirs (share/icons, share/pixmaps)", "S"),
    "xcb-util-cursor": ("low", "cursor theme dirs", "S"),
    "wayland": ("low", "libwayland-cursor's theme dir (built in /home/joe/cvcpkg-work)", "S"),
    "pango": ("low", "etc/pango and lib/pango, unused since pango 1.44", "S"),
    "ffmpeg-cli": ("low", "preset dir share/ffmpeg (FFMPEG_DATADIR); the rest is the printed configure line", "S"),
    "xz": ("medium", "message catalogs (share/locale)", "S"),
    "libadwaita": ("low", "message catalogs (built in /home/joe/cvcpkg-work)", "S"),
    "iconv": ("low", "message catalogs (built in /home/joe/cvcpkg-work)", "S"),
    "gettext": ("low", "message catalogs and scripts' prefix (built in /home/joe/cvcpkg-work; gettext -d found no compiled-in path)", "R (gettext: no lookups)"),
    "alsa-lib": ("low", "compiled-in config and plugin dirs behind relocatable-*.patch", "R (aplay -L: no lookups)"),
    "pipewire": ("low", "compiled-in module/config dirs behind relocatable-dirs.patch", "R (pw-cli: no lookups)"),
    "mstflint": ("low", "compiled-in share/mstflint behind the /proc/self/exe lookup", "R (mstconfig: no lookups)"),
    "libpq": ("low", "PostgreSQL's compiled-in dirs, used by make_relative_path to find paths relative to the program", "S"),
    "python311": ("low", "libpython's PREFIX fallback (getpath uses it only when no landmark is found), sysconfigdata, python-config, .pc", "S"),
    "python312": ("low", "as python311", "S"),
    "python313": ("low", "as python311", "S"),
    "python313t": ("low", "as python311", "S"),
    "python314": ("low", "as python311", "S"),
    "postgresql-client": ("low", "prefix= in .pc files", "S"),
    "postgresql-server": ("low", "prefix= in .pc files; pgxs Makefile.global names the build tree", "S"),
    "bfs-shell": ("low", "a build-tree path in libroot_build.so (generated attributes dir)", "S"),
    "mariadb_config": ("low", "", "S"),
}
LA_ONLY = {"curl", "flex", "gmp", "gnutls", "gsl", "idn2", "libffi", "libmp3lame", "libopus", "mpfr", "nfft3"}
HARMLESS = {
    "numpy-cp311": "numpy/__config__.py (show_config report)",
    "numpy-cp312": "numpy/__config__.py",
    "numpy-cp313": "numpy/__config__.py",
    "numpy-cp313t": "numpy/__config__.py",
    "scipy-cp311": "scipy/__config__.py (show_config report)",
    "scipy-cp312": "scipy/__config__.py",
    "scipy-cp313": "scipy/__config__.py",
    "scipy-cp313t": "scipy/__config__.py",
    "contourpy-cp312": "contourpy/util/_build_config.py",
    "contourpy-cp313": "contourpy/util/_build_config.py",
    "pymupdf-cp311": "pymupdf/_build.py",
    "pymupdf-cp312": "pymupdf/_build.py",
    "pymupdf-cp313": "pymupdf/_build.py",
    "hdf5": "libhdf5.settings and H5build_settings (H5get_libversion's build report)",
    "netcdf": "libnetcdf.settings",
    "rust": "lib/rustlib/install.log and manifest-* (rust-installer records of what it installed)",
    "texlive": "the input file names a dumped .fmt/.base records",
    "vtk": "source file names in the libraries' .rodata, cut at the extension",
    "vtk-python-cp311": "as vtk",
    "vtk-python-cp312": "as vtk",
    "vtk-python-cp313": "as vtk",
    "emsdk": "emscripten's cache/sanity.txt (built in /home/joe/cvcpkg-work)",
    "libvpx": "vpx_codec_build_config()'s configure line",
    "ffmpeg-lgpl": "avcodec_configuration()'s configure line",
    "ffmpeg": "avcodec_configuration()'s configure line",
}
ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "low (.la only)": 4, "harmless": 5}

rows = []
tsv = collections.defaultdict(lambda: [0, ""])
for f in sorted(glob.glob(os.path.join(gate, "*.json"))):
    d = json.load(open(f))
    if not d["hits"]:
        continue
    name = d["pkg"]
    base = name
    if base.startswith("shiboken6-"):
        base = "shiboken6"
    cats = collections.Counter(h["category"] for h in d["hits"])
    files = len({h["file"] for h in d["hits"]})
    home = all("/home/joe/" in h["token"] for h in d["hits"])
    if base in SEV:
        sev, what, how = SEV[base]
    elif name in HARMLESS:
        sev, what, how = "harmless", HARMLESS[name], "S"
    elif name in LA_ONLY:
        sev, what, how = "low (.la only)", "libdir and -L dirs in libtool archives", "S"
    else:
        sev, what, how = "?", "", ""
    rows.append((ORDER.get(sev, 9), name, d["ver"], sev, files, home, what, how, dict(cats)))
    for h in d["hits"]:
        k = (name, d["ver"], h["category"], h["token"][:300])
        tsv[k][0] += 1
        tsv[k][1] = tsv[k][1] or h["file"]

rows.sort()
with open(os.path.join(out_dir, "table.md"), "w") as out:
    out.write("| Severity | Package (latest, linux x86_64) | Files | What a local user can plant | Evidence |\n")
    out.write("|---|---|---|---|---|\n")
    for _o, name, ver, sev, files, home, what, how, _c in rows:
        where = " Paths under `/home/joe/cvcpkg-work` (not plantable by other users)." if home and "/home/joe/cvcpkg-work" not in what else ""
        out.write(f"| {sev} | {name} {ver} | {files} | {what}{where} | {how} |\n")
with open(os.path.join(out_dir, "findings-linux-x86_64.tsv"), "w") as out:
    out.write("package\tversion\tcategory\tfiles\texample_file\tpath\n")
    for (name, ver, cat, tok), (n, ex) in sorted(tsv.items()):
        out.write(f"{name}\t{ver}\t{cat}\t{n}\t{ex}\t{tok}\n")
print(collections.Counter(r[3] for r in rows))
print([r[1] for r in rows if r[3] == "?"])
