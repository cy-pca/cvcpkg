#!/usr/bin/env bash
# recipes/jq/build.sh — build jq 1.8.2 (autotools) with the oniguruma 6.9.10
# and decNumber it carries in vendor/, so it needs nothing but the C library.
#
# The release tarball ships a generated ./configure and the generated parser
# and lexer (src/parser.c, src/lexer.c) and man page (jq.1.prebuilt); with
# maintainer mode and the docs off, the build runs neither bison, flex nor
# the docs' Python.  Everything configure would otherwise probe the build host
# for is set explicitly: --with-oniguruma=builtin never links a libonig from
# the host or the prefix.  See the notes in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

# Release is -O2 without debug information; Debug is -g -O0, for gdb.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1 _cflags="-g -O0" ;;
    *)        _debug=0 _cflags="-O2" ;;
esac
export CFLAGS="${_cflags}${CFLAGS:+ ${CFLAGS}}"

# Shared (the default): bin/jq loads lib/libjq.so.1 through $ORIGIN/../lib,
# and oniguruma is built static and PIC and linked into libjq.so.1, which
# exports only its jq_*/jv_* API (upstream's -export-symbols-regex), so the
# bundle ships no libonig.so.5 of its own to shadow a system one.  libtool
# takes a package list for --enable-shared/--enable-static/--with-pic:
# PACKAGE is "jq" for jq and "onig" for the vendored oniguruma, which
# configure runs with the same arguments.  bin/jq itself must contain no
# oniguruma: regex-depth-limit-in-libjq.patch moves upstream's one oniguruma
# call in main() (the GHSA-f946-j5j2-4w5m parse depth limit) into jq_init(),
# so the limit reaches the copy in libjq.so.1 and the linker takes nothing
# from libonig.a for bin/jq.  Checked after the install below.
# Static: libjq.a and libonig.a, linked into bin/jq; libonig.a's objects are
# then added to lib/libjq.a, so -ljq is all a static consumer needs too.
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _link_args=(--disable-shared --enable-static)
else
    _link_args=(--enable-shared=jq --enable-static=onig --with-pic=onig)
    _origin_rpath="$(cvc_make_origin_rpath ../lib)"    # assigned alone so a missing helper stops the build
    export LDFLAGS="${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"
fi

cd "${CVC_SOURCE_DIR}"
./configure --prefix="${CVC_INSTALL_DIR}" \
    --disable-dependency-tracking \
    --disable-maintainer-mode \
    --disable-docs \
    --disable-valgrind \
    --disable-asan \
    --disable-ubsan \
    --disable-gcov \
    --disable-error-injection \
    --disable-all-static \
    --enable-decnum \
    --with-oniguruma=builtin \
    "${_link_args[@]}"

# `jq --build-configuration` prints configure's arguments (src/config_opts.inc,
# from `config.status --config`).  Leave out --prefix, this build's scratch
# install dir: the bundle is unpacked somewhere else.  Leave out the shared
# build's LDFLAGS too: it holds the rpath above in make's escaping
# ('LDFLAGS=-Wl,-rpath,\$$ORIGIN/../lib'), which is no flag anyone could reuse.
# make does not remake the file once it exists.
make src/config_opts.inc
# --prefix is the first argument, quoted only if the path needs it; LDFLAGS is
# quoted, as it holds a $.
sed -i.orig -e "s|\"'--prefix=[^']*' *|\"|" -e "s|\"--prefix=[^ \"]* *|\"|" \
    -e "s| *'LDFLAGS=[^']*'||" src/config_opts.inc
rm -f src/config_opts.inc.orig
if grep -q -F -- "${CVC_INSTALL_DIR}" src/config_opts.inc; then
    echo "error: src/config_opts.inc still names ${CVC_INSTALL_DIR}" >&2
    exit 1
fi
if grep -q -F 'ORIGIN' src/config_opts.inc; then
    echo "error: src/config_opts.inc still has the rpath LDFLAGS: $(cat src/config_opts.inc)" >&2
    exit 1
fi

make -j "${CVC_JOBS}"
make install

# What the vendored oniguruma's own `make install` put beside jq: its static
# library (already linked into libjq), headers, onig-config and oniguruma.pc.
# They would make this bundle an oniguruma provider; jq.h and jv.h do not
# include oniguruma.h.
_lib="${CVC_INSTALL_DIR}/lib"
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    # Add libonig.a's members to libjq.a (ar q appends, so a member name both
    # archives have cannot replace one of jq's).
    _onig_objs="${CVC_BUILD_DIR}/jq-onig-objs"
    rm -rf "${_onig_objs}"
    mkdir -p "${_onig_objs}"
    ( cd "${_onig_objs}" && "${AR:-ar}" x "${_lib}/libonig.a" )
    "${AR:-ar}" q "${_lib}/libjq.a" "${_onig_objs}"/*.o
    "${RANLIB:-ranlib}" "${_lib}/libjq.a"
    rm -rf "${_onig_objs}"
fi
rm -f "${_lib}/libonig."* "${_lib}/pkgconfig/oniguruma.pc" "${CVC_INSTALL_DIR}/bin/onig-config" \
    "${CVC_INSTALL_DIR}/include/oniguruma.h" "${CVC_INSTALL_DIR}/include/oniggnu.h" \
    "${CVC_INSTALL_DIR}/include/onigposix.h"
rm -rf "${_lib}/cmake/oniguruma"
# libtool archives name this build's install dir; libjq.pc carries the link
# information (rewritten to ${pcfiledir} below).
find "${CVC_INSTALL_DIR}" -name '*.la' -delete
cvc_rewrite_install_paths

# Fail here, not on a node, if oniguruma did not end up inside jq: nothing may
# need a libonig, the regex engine must be compiled into libjq.so.1 (shared) or
# bin/jq and lib/libjq.a (static), and libjq.so.1 must not export it.  In the
# shared build bin/jq must hold no oniguruma of its own either: a second copy
# there (what upstream's main() pulled in) is where the parse depth limit went
# instead of libjq's.
_jq="${CVC_INSTALL_DIR}/bin/jq"
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _engine=("${_jq}" "${_lib}/libjq.a")
else
    _engine=("${_lib}/libjq.so.1")
    if grep -q -i ' onig' <<<"$(nm -D --defined-only "${_lib}/libjq.so.1")"; then
        echo "error: lib/libjq.so.1 exports oniguruma symbols" >&2
        exit 1
    fi
    _jq_syms="$(nm --defined-only "${_jq}")"
    grep -q -E ' T main$' <<<"${_jq_syms}" \
        || { echo "error: nm finds no symbol table in bin/jq to check for oniguruma" >&2; exit 1; }
    _jq_onig="$(grep -i -E ' [a-z] (onig|ParseDepthLimit)' <<<"${_jq_syms}" || true)"
    if [[ -n "${_jq_onig}" ]]; then
        echo "error: bin/jq carries its own oniguruma ($(wc -l <<<"${_jq_onig}") symbols, e.g. $(head -1 <<<"${_jq_onig}"))" >&2
        exit 1
    fi
fi
for _o in "${_engine[@]}"; do
    grep -q -E ' [tT] onig_new$' <<<"$(nm "${_o}" 2>/dev/null)" \
        || { echo "error: ${_o#"${CVC_INSTALL_DIR}"/} does not define onig_new" >&2; exit 1; }
done
for _o in "${_jq}" "${_lib}"/libjq.so*; do
    [[ -f "${_o}" && ! -L "${_o}" ]] || continue
    if grep -q 'NEEDED.*libonig' <<<"$(readelf -d "${_o}")"; then
        echo "error: ${_o#"${CVC_INSTALL_DIR}"/} needs libonig" >&2
        exit 1
    fi
done

# Debug information only where asked for.
for _o in "${_jq}" "${_lib}"/libjq.so.1; do
    [[ -f "${_o}" ]] || continue
    if grep -q '\.debug_info' <<<"$(readelf -S "${_o}")"; then _has=1; else _has=0; fi
    if (( _has != _debug )); then
        echo "error: ${_o#"${CVC_INSTALL_DIR}"/} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
        exit 1
    fi
done
