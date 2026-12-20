#!/usr/bin/env bash
# recipes/firefox-esr/test.sh — smoke test the staged Firefox ESR.
#
#  1. `firefox --headless --version` from the prefix reports the pinned
#     release: bin/firefox on linux and macos; on windows the real
#     libexec\firefox-esr\firefox.exe and the bin\firefox.cmd shim.
#  2. linux and windows: distribution/policies.json (the DisableAppUpdate
#     policy) is in place.
#  3. A headless WebDriver session through geckodriver (a build dependency of
#     this recipe): it loads a data: URL, reads the title back, runs a script
#     and checks the browser version and user agent.
#  4. Relocation: a copy of libexec/firefox-esr in another directory starts
#     and reports the same version.
#
# Linux: Firefox needs host libraries cvcpkg does not provide (GTK 3, ALSA,
# the X11 client libraries, D-Bus). The test lists any that are missing and
# then SKIPS the launches, unless CVC_FIREFOX_REQUIRE_LAUNCH=1 makes that a
# failure.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"
RELEASE="$(awk '$1 == "release" { print $2 }' "${RECIPE_DIR}/release.lock")"
VERSION="${RELEASE%esr}"
MAJOR="${VERSION%%.*}"
P="${CVC_INSTALL_DIR}"
D="${P}/libexec/firefox-esr"

echo "-- firefox-esr smoke test (${CVC_PLATFORM:-native}, Firefox ${RELEASE}) --"

fx_in() {  # $1 = a libexec/firefox-esr directory -> its firefox executable
    if [ -f "$1/firefox.exe" ]; then echo "$1/firefox.exe"
    elif [ -d "$1/Firefox.app" ]; then echo "$1/Firefox.app/Contents/MacOS/firefox"
    else echo "$1/firefox"; fi
}
FX="$(fx_in "${D}")"
[ -f "${FX}" ] || { echo "FAIL: no Firefox executable at ${FX}"; exit 1; }
case "${FX}" in
    *.exe) OS=windows ;;
    *.app/*) OS=macos ;;
    *) OS=linux ;;
esac

T="$(mktemp -d)"
GD_PID=""
cleanup() {
    if [ -n "${GD_PID}" ]; then kill "${GD_PID}" 2>/dev/null || true; wait "${GD_PID}" 2>/dev/null || true; fi
    rm -rf "${T}"
}
trap cleanup EXIT

check_version() {  # $1 = label, then the command
    local label="$1" out
    shift
    out="$("$@" 2>&1 | tr -d '\r')" || { echo "${out}"; echo "FAIL: ${label} exited non-zero"; exit 1; }
    case "${out}" in
        *"Mozilla Firefox ${RELEASE}"*) echo "  OK: ${label}: ${out}" ;;
        *) echo "${out}"; echo "FAIL: ${label} did not report Mozilla Firefox ${RELEASE}"; exit 1 ;;
    esac
}

# ── 2. update policy (before any launch, so it is checked on every host) ──
if [ "${OS}" != "macos" ]; then
    grep -q '"DisableAppUpdate": *true' "${D}/distribution/policies.json" \
        || { echo "FAIL: ${D}/distribution/policies.json does not disable app updates"; exit 1; }
    echo "  OK: distribution/policies.json disables Firefox's own updater"
fi

# ── host libraries (linux) ────────────────────────────────────────────
if [ "${OS}" = "linux" ] && command -v ldd >/dev/null 2>&1; then
    missing=""
    for obj in "${D}/libxul.so" "${D}/firefox-bin"; do
        # Firefox loads its own libraries by absolute path (dependentlibs.list)
        # before libxul, and they carry no RUNPATH, so ldd is pointed at its
        # directory first. Otherwise a host NSS older than Mozilla's answers for
        # libnss3.so and ldd reports the NSS versions libxul.so needs as missing
        # (GitHub's ubuntu-22.04 runners), though Firefox never loads that copy.
        out="$(LD_LIBRARY_PATH="${D}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" ldd "${obj}" 2>&1 || true)"
        # "libfoo.so.1 => not found": a library the host does not have.
        for lib in $(printf '%s\n' "${out}" | awk '$2 == "=>" && $3 == "not" { print $1 }'); do
            case " ${missing} " in *" ${lib} "*) ;; *) missing="${missing} ${lib}" ;; esac
        done
        # "<obj>: <lib>: version `X' not found": a host library too old.
        old="$(printf '%s\n' "${out}" | grep "version .* not found" || true)"
        if [ -n "${old}" ]; then
            printf '%s\n' "${old}" | sed 's/^/  /'
            missing="${missing} (host library versions above)"
        fi
    done
    if [ -n "${missing}" ]; then
        echo "  Host is missing shared libraries Firefox needs:${missing}"
        echo "  (Debian/Ubuntu: libgtk-3-0 libasound2 libx11-xcb1 libdbus-1-3, with a t64"
        echo "   suffix on Ubuntu 24.04; see the recipe notes.)"
        if [ "${CVC_FIREFOX_REQUIRE_LAUNCH:-0}" = "1" ]; then
            echo "FAIL: CVC_FIREFOX_REQUIRE_LAUNCH=1 and host libraries are missing"; exit 1
        fi
        echo "  SKIP: launching Firefox (set CVC_FIREFOX_REQUIRE_LAUNCH=1 to make this fatal)"
        echo "-- firefox-esr smoke test passed (launch skipped) --"
        exit 0
    fi
    echo "  OK: every host library Firefox links resolves"
fi

# ── 1. version from the prefix ────────────────────────────────────────
check_version "libexec firefox --headless --version" "${FX}" --headless --version
if [ "${OS}" = "windows" ]; then
    check_version "bin\\firefox.cmd --headless --version" \
        cmd.exe //d //c "$(cygpath -w "${P}/bin/firefox.cmd")" --headless --version
else
    check_version "bin/firefox --headless --version" "${P}/bin/firefox" --headless --version
fi

# ── 3. headless WebDriver session through geckodriver ─────────────────
GD=""
for pre in "${CVC_BUILD_PREFIX:-}" "${CVC_DEPS_PREFIX:-}" "${P}"; do
    [ -n "${pre}" ] || continue
    for n in geckodriver.exe geckodriver; do
        if [ -f "${pre}/bin/${n}" ]; then GD="${pre}/bin/${n}"; break 2; fi
    done
done
[ -n "${GD}" ] || { echo "FAIL: geckodriver (a build dependency) not found in the build or deps prefix"; exit 1; }
echo "  geckodriver: ${GD}"

fx_json="${FX}"
profiles="${T}/profiles"
mkdir -p "${profiles}"
if [ "${OS}" = "windows" ]; then
    fx_json="$(cygpath -m "${FX}")"
    profiles="$(cygpath -w "${profiles}")"
fi

status=""
for attempt in 1 2 3 4 5; do
    PORT=$((20000 + RANDOM % 20000))
    "${GD}" --host 127.0.0.1 --port "${PORT}" --profile-root "${profiles}" >"${T}/gd.log" 2>&1 &
    GD_PID=$!
    for _ in $(seq 1 50); do
        status="$(curl -fsS "http://127.0.0.1:${PORT}/status" 2>/dev/null || true)"
        [ -n "${status}" ] && break
        kill -0 "${GD_PID}" 2>/dev/null || break
        sleep 0.2
    done
    [ -n "${status}" ] && break
    kill "${GD_PID}" 2>/dev/null || true
    wait "${GD_PID}" 2>/dev/null || true
    GD_PID=""
done
[ -n "${status}" ] || { cat "${T}/gd.log"; echo "FAIL: geckodriver never answered /status"; exit 1; }

WD="http://127.0.0.1:${PORT}"
wd() {  # $1 = method, $2 = path, [$3 = JSON body]
    if [ $# -ge 3 ]; then
        curl -sS --max-time 120 -X "$1" -H 'Content-Type: application/json' --data "$3" "${WD}$2"
    else
        curl -sS --max-time 120 -X "$1" "${WD}$2"
    fi
}
fail_wd() { echo "  response: $1"; echo "  geckodriver log:"; sed 's/^/    /' "${T}/gd.log" | tail -40; echo "FAIL: $2"; exit 1; }

caps='{"capabilities":{"alwaysMatch":{"browserName":"firefox","moz:firefoxOptions":{"binary":"'"${fx_json}"'","args":["-headless"]}}}}'
resp="$(wd POST /session "${caps}")"
sid="$(echo "${resp}" | sed -n 's/.*"sessionId":"\([^"]*\)".*/\1/p')"
[ -n "${sid}" ] || fail_wd "${resp}" "no WebDriver session"
bver="$(echo "${resp}" | sed -n 's/.*"browserVersion":"\([^"]*\)".*/\1/p')"
[ "${bver}" = "${VERSION}" ] || fail_wd "${resp}" "the session's browserVersion is '${bver}', expected ${VERSION}"
echo "  OK: headless session ${sid} on Firefox ${bver}"

page='data:text/html;charset=utf-8,%3Ctitle%3Ecvcpkg%3C%2Ftitle%3E%3Ch1%20id%3D%22h%22%3Ehello%3C%2Fh1%3E%3Cscript%3Edocument.getElementById(%22h%22).textContent%3D%22cvcpkg%20%22%2B(6*7)%3C%2Fscript%3E'
resp="$(wd POST "/session/${sid}/url" '{"url":"'"${page}"'"}')"
case "${resp}" in *'"value":null'*) ;; *) fail_wd "${resp}" "navigation failed" ;; esac
resp="$(wd GET "/session/${sid}/title")"
case "${resp}" in *'"value":"cvcpkg"'*) ;; *) fail_wd "${resp}" "the page title did not come back" ;; esac
resp="$(wd POST "/session/${sid}/execute/sync" \
    '{"script":"return document.getElementById(\"h\").textContent + \" | \" + navigator.userAgent","args":[]}')"
case "${resp}" in
    *"cvcpkg 42 | "*"Firefox/${MAJOR}.0"*) ;;
    *) fail_wd "${resp}" "the page script or the user agent is wrong" ;;
esac
echo "  OK: loaded a data: URL, read its title, ran its script: $(echo "${resp}" | sed -n 's/.*"value":"\([^"]*\)".*/\1/p')"
resp="$(wd DELETE "/session/${sid}")"
case "${resp}" in *'"value":null'*) ;; *) fail_wd "${resp}" "ending the session failed" ;; esac
kill "${GD_PID}" 2>/dev/null || true
wait "${GD_PID}" 2>/dev/null || true
GD_PID=""
echo "  OK: WebDriver session closed"

# ── 4. relocation ─────────────────────────────────────────────────────
MOVED="${T}/moved/libexec/firefox-esr"
mkdir -p "$(dirname "${MOVED}")"
cp -pR "${D}" "${MOVED}"
check_version "relocated copy --headless --version" "$(fx_in "${MOVED}")" --headless --version

echo "-- firefox-esr smoke test passed --"
