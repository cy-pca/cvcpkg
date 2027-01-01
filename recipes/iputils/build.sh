#!/usr/bin/env bash
# recipes/iputils/build.sh -- build ping, tracepath and arping from iputils
# 20250605 with meson, linked against nothing but the C library, plus the ping4
# and ping6 links.
#
# Every option is set explicitly (see the notes in recipe.yaml): no libcap, no
# libidn2, no gettext, no clockdiff, no setcap/setuid at install.  The man
# pages are the ones the release tarball ships pre-generated in doc/; meson
# installs those and never looks for xsltproc.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

export PATH="${CVC_DEPS_PREFIX}/bin${CVC_BUILD_PREFIX:+:${CVC_BUILD_PREFIX}/bin}:${PATH}"

# The only pkg-config lookup left is meson.build's optional dependency('systemd'),
# which reads the host's systemd.pc when there is one.  Nothing here installs a
# unit either way; looking only in the prefix keeps the configuration the same on
# every builder.
export PKG_CONFIG_LIBDIR="${CVC_DEPS_PREFIX}/lib/pkgconfig"
unset PKG_CONFIG_PATH

# git-version.h comes from meson's vcs_tag: `git describe` in the source tree, or
# the project version when that fails.  The tree is a copy of the source package,
# but it may sit inside some other checkout (a CI workspace), whose describe
# output would become ping -V's version.  Stop git's search at the tree itself.
GIT_CEILING_DIRECTORIES="$(dirname "${CVC_SOURCE_DIR}")"
export GIT_CEILING_DIRECTORIES

case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _buildtype=(--buildtype=debug); _debug=1 ;;
    *)        _buildtype=(--buildtype=release -Doptimization=2); _debug=0 ;;
esac

meson setup "${CVC_BUILD_DIR}" "${CVC_SOURCE_DIR}" \
    --wrap-mode=nofallback \
    --prefix="${CVC_INSTALL_DIR}" \
    --bindir=bin \
    --datadir=share \
    --mandir=share/man \
    "${_buildtype[@]}" \
    -DBUILD_PING=true \
    -DBUILD_TRACEPATH=true \
    -DBUILD_ARPING=true \
    -DBUILD_CLOCKDIFF=false \
    -DUSE_CAP=false \
    -DUSE_IDN=false \
    -DUSE_GETTEXT=false \
    -DBUILD_MANS=true \
    -DBUILD_HTML_MANS=false \
    -DNO_SETCAP_OR_SUID=true \
    -DINSTALL_SYSTEMD_UNITS=false \
    -DSKIP_TESTS=true

ninja -C "${CVC_BUILD_DIR}" -j "${CVC_JOBS}"
ninja -C "${CVC_BUILD_DIR}" install

_tools=(ping tracepath arping)

# meson installs the tarball's HTML pages beside the man pages (doc/meson.build
# installs both or neither); only the man pages ship.
rm -rf "${CVC_INSTALL_DIR}/share/iputils"

# The man pages must be the tarball's own: if doc/ lacked one, meson would have
# looked for xsltproc to generate them.
for _t in "${_tools[@]}"; do
    if ! cmp -s "${CVC_SOURCE_DIR}/doc/${_t}.8" "${CVC_INSTALL_DIR}/share/man/man8/${_t}.8"; then
        echo "error: share/man/man8/${_t}.8 is not the release tarball's doc/${_t}.8" >&2
        exit 1
    fi
done

# ping4 and ping6, as Ubuntu's iputils-ping installs them (ping4 -> ping,
# ping4.8.gz -> ping.8.gz): ping takes the address family from the last
# character of the name it was run as (ping/ping.c), so each is a relative link,
# to ping and to its man page.  meson installs neither.
for _f in 4 6; do
    ln -sfn ping "${CVC_INSTALL_DIR}/bin/ping${_f}"
    ln -sfn ping.8 "${CVC_INSTALL_DIR}/share/man/man8/ping${_f}.8"
done

# Fail here, not in a container, if the install is not what the recipe says it is.
_extra="$(cd "${CVC_INSTALL_DIR}" && find . -mindepth 1 ! -type d \
    ! -path ./bin/ping ! -path ./bin/tracepath ! -path ./bin/arping \
    ! -path ./bin/ping4 ! -path ./bin/ping6 \
    ! -path ./share/man/man8/ping.8 ! -path ./share/man/man8/tracepath.8 \
    ! -path ./share/man/man8/arping.8 \
    ! -path ./share/man/man8/ping4.8 ! -path ./share/man/man8/ping6.8 \
    ! -path './share/licenses/*' | sort)"
if [[ -n "${_extra}" ]]; then
    echo "error: the install has files the recipe does not ship:" >&2
    echo "${_extra}" >&2
    exit 1
fi
for _t in "${_tools[@]}"; do
    _b="${CVC_INSTALL_DIR}/bin/${_t}"
    # No setuid/setgid bit and no file capabilities: a relocatable bundle cannot
    # carry them, and ping works without them (see the notes).
    if [[ -u "${_b}" || -g "${_b}" ]]; then
        echo "error: bin/${_t} is setuid or setgid" >&2
        exit 1
    fi
    if command -v getcap >/dev/null 2>&1 && [[ -n "$(getcap "${_b}" 2>/dev/null)" ]]; then
        echo "error: bin/${_t} has file capabilities: $(getcap "${_b}")" >&2
        exit 1
    fi
    # Only the C library: anything else (libcap, libidn2, libintl) means an option
    # above did not take.
    while read -r _n; do
        case "${_n}" in
            libc.so.*|libm.so.*|libresolv.so.*|ld-linux*.so.*) ;;
            *) echo "error: bin/${_t} needs ${_n}" >&2; exit 1 ;;
        esac
    done < <(readelf -d "${_b}" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p')
    # Release has no debug information (meson's release buildtype has no -g) and
    # keeps the symbol table; Debug has it, for gdb.
    if readelf -S "${_b}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
    if (( _has != _debug )); then
        echo "error: bin/${_t} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
        exit 1
    fi
done

# -V prints the version git-version.h was given, which must be the release's, and
# then the features compiled in, which must be none of the optional ones.
for _t in "${_tools[@]}"; do
    _v="$("${CVC_INSTALL_DIR}/bin/${_t}" -V)"
    if [[ "${_v}" != "${_t} from iputils 20250605"$'\n'"libcap: no, IDN: no, NLS: no, "* ]]; then
        echo "error: ${_t} -V says:" >&2
        echo "${_v}" >&2
        echo "  not '${_t} from iputils 20250605' and 'libcap: no, IDN: no, NLS: no, ...'" >&2
        exit 1
    fi
done
