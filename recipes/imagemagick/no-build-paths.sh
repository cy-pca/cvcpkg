# recipes/imagemagick/no-build-paths.sh: sourced by build.sh, build-wasm.sh and
# build-wasi.sh.  No build directory may be compiled into the bundle: /tmp is
# world-writable, and cvc.26's libMagickCore read delegates.xml (shell command
# templates), policy.xml, log.xml and the rest from the job's
# /tmp/cvcpkg-builder/.../install, which any local user can create.  The
# library finds its own files relative to itself, and the site's in
# /etc/ImageMagick-7 (relocatable-config-and-module-paths.patch); these two
# steps remove what configure and make install still write there.

# The job's directories and the recipe's own, one "dir<TAB>placeholder" per
# line, longest first so a nested one is matched whole.
_im_build_dirs() {
    local d
    {
        for d in "${CVC_INSTALL_DIR:-}" "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}" \
                 "${CVC_HOST_PREFIX:-}" "${CVC_BUILD_DIR:-}" "${CVC_SOURCE_DIR:-}"; do
            d="${d%/}"
            if [ -n "$d" ]; then printf '%s\t%s\t${prefix}\n' "${#d}" "$d"; fi
        done
        d="${SCRIPT_DIR:-}"
        d="${d%/}"
        if [ -n "$d" ]; then printf '%s\t%s\t${recipe}\n' "${#d}" "$d"; fi
    } | sort -rn | cut -f2- | awk -F '\t' '!seen[$1]++'
}

# _im_replace FILE FROM TO: every FROM in FILE (a literal string) becomes TO.
_im_replace() {
    awk -v d="$2" -v r="$3" '{
        out = ""
        while ((i = index($0, d)) > 0) {
            out = out substr($0, 1, i - 1) r
            $0 = substr($0, i + length(d))
        }
        print out $0
    }' "$1" > "$1.cvc-tmp"
    cat "$1.cvc-tmp" > "$1"
    rm -f "$1.cvc-tmp"
}

# After configure, in the source dir.  configure writes the install dir into
# MagickCore/magick-baseconfig.h as absolute *_PATH defines (CONFIGURE_PATH,
# SHARE_PATH, LIBRARY_ABSOLUTE_PATH, ...), which the patched library no longer
# uses.  They are deleted before make: a use the patch missed then fails to
# compile instead of baking the path in, and the installed header names none.
im_drop_path_defines() {
    local h=MagickCore/magick-baseconfig.h d r
    while IFS=$'\t' read -r d r; do
        awk -v d="$d" '!(/^[[:space:]]*#[[:space:]]*define[[:space:]]/ && index($0, d))' \
            "$h" > "$h.cvc-tmp"
        cat "$h.cvc-tmp" > "$h"
        rm -f "$h.cvc-tmp"
    done < <(_im_build_dirs)
    while IFS=$'\t' read -r d r; do
        if grep -q -F -- "$d" "$h"; then
            echo "imagemagick: $h still names $d:" >&2
            grep -n -F -- "$d" "$h" >&2
            exit 1
        fi
    done < <(_im_build_dirs)
}

# After make install.
im_scrub_install() {
    local f d r
    # Libtool archives name the install dir and the deps' -L dirs, and serve
    # only a consumer's libtool link.
    find "${CVC_INSTALL_DIR}" -name '*.la' -type f -delete
    # bin/Magick*-config run the pkg-config configure found, which is a host
    # tool in a build prefix (cross builds: the host-tools prefix), and not part
    # of this package.  They set PKG_CONFIG_LIBDIR to the bundle's own
    # lib/pkgconfig, so the pkg-config on PATH answers for the bundle.
    for f in "${CVC_INSTALL_DIR}"/bin/*-config; do
        [ -f "$f" ] || continue
        while IFS=$'\t' read -r d r; do
            awk -v pre="$d/bin/" '{
                out = ""
                s = $0
                while ((i = index(s, pre)) > 0) {
                    rest = substr(s, i + length(pre))
                    if (match(rest, /^[A-Za-z0-9_.+-]*pkg-config/))
                        out = out substr(s, 1, i - 1)
                    else
                        out = out substr(s, 1, i + length(pre) - 1)
                    s = rest
                }
                print out s
            }' "$f" > "$f.cvc-tmp"
            cat "$f.cvc-tmp" > "$f"
            rm -f "$f.cvc-tmp"
        done < <(_im_build_dirs)
    done
    # configure.xml is what `magick -list configure` and GetConfigureOption()
    # print (PREFIX, SHARE_PATH, the configure line, CFLAGS, LIBS ...); nothing
    # in ImageMagick searches its paths.  The prefix the bundle is unpacked
    # into is unknown here, so the build's directories become ${prefix}, and
    # the recipe's (wasi-compat/) ${recipe}.
    while IFS= read -r -d '' f; do
        while IFS=$'\t' read -r d r; do
            _im_replace "$f" "$d" "$r"
        done < <(_im_build_dirs)
    done < <(find "${CVC_INSTALL_DIR}/lib" -path '*/ImageMagick-*/config-*/configure.xml' -type f -print0)
}
