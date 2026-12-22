#!/usr/bin/env bash
# recipes/_common/prebuilt-fetch.sh — download and verify one upstream release
# asset for the build host, from the recipe's own `source:` block.
#
# For recipes that repackage an upstream binary release (opentofu,
# terraform-provider-incus, prometheus, node-exporter, gnmic).  The asset to
# fetch is read from recipe.yaml, so the sha256 there is the one enforced, not
# a copy kept in step with the script:
#
#     source:
#       type: prebuilt
#       base_url: https://github.com/<owner>/<repo>/releases/download/v1.2.3
#       artifacts:
#         linux-x86_64:
#           file: tool_1.2.3_linux_amd64.tar.gz
#           sha256: "<64 hex>"
#         linux-arm64:
#           file: tool_1.2.3_linux_arm64.tar.gz
#           sha256: "<64 hex>"
#
# The artifact key is `<os>-<arch>` of the build host (linux-x86_64,
# linux-arm64, macos-arm64, ...).  A host with no entry fails the build.
#
# Offline builds: when CVC_PREBUILT_DIR names a directory that already holds
# the asset (same file name), it is used instead of base_url.  The sha256 is
# checked either way.
#
# Deliberately does NOT source _common/env-${CVC_PLATFORM}.sh: nothing here
# compiles.
#
# Usage, from a recipe's build.sh:
#     source "$(cd "$(dirname "$0")" && pwd)/../_common/prebuilt-fetch.sh"
#     asset="$(cvc_prebuilt_fetch "${CVC_BUILD_DIR}")"   # path of the verified file

_cvc_prebuilt_die() { echo "prebuilt-fetch: $*" >&2; exit 1; }

# The recipe directory: where the calling build.sh lives.
_cvc_prebuilt_recipe_dir() { cd "$(dirname "${BASH_SOURCE[2]}")" && pwd; }

# sha256 of a file, read on stdin so no host escapes the name in its output.
cvc_prebuilt_sha256() {
    local h
    if command -v sha256sum >/dev/null 2>&1; then
        h="$(sha256sum < "$1" | awk '{print $1}')"
    elif command -v sha256 >/dev/null 2>&1; then
        h="$(sha256 -q < "$1")"
    elif command -v shasum >/dev/null 2>&1; then
        h="$(shasum -a 256 < "$1" | awk '{print $1}')"
    else
        h="$(openssl dgst -sha256 < "$1" | awk '{print $NF}')"
    fi
    echo "${h#\\}"
}

# The build host's artifact key: linux-x86_64, linux-arm64, macos-arm64, ...
cvc_prebuilt_key() {
    local os arch
    case "$(uname -s)" in
        Linux)   os="linux" ;;
        Darwin)  os="macos" ;;
        FreeBSD) os="freebsd" ;;
        *) _cvc_prebuilt_die "unsupported host OS $(uname -s)" ;;
    esac
    case "$(uname -m)" in
        x86_64|amd64)  arch="x86_64" ;;
        aarch64|arm64) arch="arm64" ;;
        *) _cvc_prebuilt_die "unsupported host arch $(uname -m)" ;;
    esac
    echo "${os}-${arch}"
}

# One field of recipe.yaml's source block: `base_url`, or `file` / `sha256`
# under artifacts.<key>.  Two-space indent, as the recipes write it; quotes
# stripped.
_cvc_prebuilt_field() {  # $1 = recipe dir, $2 = field, $3 = artifact key (or "")
    awk -v field="$2" -v key="$3" '
        { sub(/\r$/, "") }
        /^source:/ { in_src = 1; next }
        /^[^ #]/ { in_src = 0 }
        !in_src { next }
        key == "" && /^  [a-z_]+:/ && $1 == field ":" { v = $2; gsub(/"/, "", v); print v; exit }
        /^    [a-z0-9_-]+:[ ]*$/ { cur = $1; sub(/:$/, "", cur); next }
        key != "" && cur == key && /^      / && $1 == field ":" { v = $2; gsub(/"/, "", v); print v; exit }
    ' "$1/recipe.yaml"
}

# Download (or take from CVC_PREBUILT_DIR) this host's asset into $1, check its
# sha256 against recipe.yaml, and print the file's path.
cvc_prebuilt_fetch() {  # $1 = directory to put the asset in
    local rdir key base file sha dest actual
    rdir="$(_cvc_prebuilt_recipe_dir)"
    key="$(cvc_prebuilt_key)"
    base="$(_cvc_prebuilt_field "${rdir}" base_url "")"
    file="$(_cvc_prebuilt_field "${rdir}" file "${key}")"
    sha="$(_cvc_prebuilt_field "${rdir}" sha256 "${key}")"
    [ -n "${base}" ] || _cvc_prebuilt_die "no source.base_url in ${rdir}/recipe.yaml"
    [ -n "${file}" ] && [ -n "${sha}" ] \
        || _cvc_prebuilt_die "no source.artifacts.${key} (file + sha256) in ${rdir}/recipe.yaml"
    mkdir -p "$1"
    dest="$1/${file}"
    if [ -n "${CVC_PREBUILT_DIR:-}" ] && [ -f "${CVC_PREBUILT_DIR}/${file}" ]; then
        echo "Using ${CVC_PREBUILT_DIR}/${file}" >&2
        cp "${CVC_PREBUILT_DIR}/${file}" "${dest}"
    else
        echo "Downloading ${base}/${file} ..." >&2
        curl -fsSL --retry 3 -o "${dest}" "${base}/${file}" >&2
    fi
    actual="$(cvc_prebuilt_sha256 "${dest}")"
    [ "${actual}" = "${sha}" ] \
        || _cvc_prebuilt_die "sha256 mismatch for ${file}: expected ${sha}, got ${actual}"
    echo "sha256 OK (${file} ${actual})" >&2
    echo "${dest}"
}
