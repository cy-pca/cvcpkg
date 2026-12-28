#!/usr/bin/env bash
# recipes/mstflint/test.sh — check the installed mstlink and mstreg without a
# device: the version is 4.38.1, mstlink's help lists the options the 4.38
# fixes are for (cable EEPROM write, module PRBS test mode on the host side,
# NIC test mode, transceiver loopback), the PRM databases are beside the
# binaries, and the binaries load nothing but the OS's libraries and the
# prefix's expat, from a copy of the prefix moved somewhere else.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
echo "-- mstflint test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for b in mstlink mstreg; do
    test -x "${P}/bin/${b}" || fail "bin/${b} missing"
done
for t in hca switch gpu; do
    test -f "${P}/share/mstflint/prm_dbs/${t}/ext/register_access_table.adb" \
        || fail "share/mstflint/prm_dbs/${t}/ext/register_access_table.adb missing"
done
ok "mstlink, mstreg and the PRM databases present"

# Run each check from a copy of the prefix at another path, so nothing can
# come from the directory the package was built in.
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved"
cp -Rp "${P}/." "${T}/moved/"
if [[ -d "${CVC_DEPS_PREFIX:-}/lib" ]]; then
    # expat, as a consumer's prefix would hold it.
    mkdir -p "${T}/moved/lib"
    cp -Pp "${CVC_DEPS_PREFIX}"/lib/libexpat.so* "${T}/moved/lib/" 2>/dev/null || true
fi
M="${T}/moved"

v="$(env -u LD_LIBRARY_PATH "${M}/bin/mstlink" --version 2>&1)" || fail "mstlink --version: ${v}"
echo "${v}" | sed 's/^/    /'
echo "${v}" | grep -q 'mstflint 4\.38\.1' || fail "mstlink --version does not report mstflint 4.38.1"
v="$(env -u LD_LIBRARY_PATH "${M}/bin/mstreg" --version 2>&1)" || fail "mstreg --version: ${v}"
echo "${v}" | grep -q 'mstflint 4\.38\.1' || fail "mstreg --version does not report mstflint 4.38.1"
ok "mstlink and mstreg report mstflint 4.38.1"

h="$(env -u LD_LIBRARY_PATH "${M}/bin/mstlink" -h 2>&1)" || true
for opt in '--cable' '--write' '--prbs_select' '--prbs_mode' '--test_mode' '--loopback' '--side' '--state'; do
    echo "${h}" | grep -q -e "${opt}\b" || fail "mstlink -h does not list ${opt}"
done
echo "${h}" | grep -q 'TRAN(transceiver-level loopback' || fail "mstlink -h does not list the TRAN loopback"
ok "mstlink -h lists --cable --write/--prbs_select/--prbs_mode, --test_mode and -l TRAN with --side/--state"

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) ok "no ELF checks on ${CVC_PLATFORM}"; exit 0 ;;
esac

if command -v readelf >/dev/null 2>&1; then
    for b in mstlink mstreg; do
        needed="$(readelf -d "${M}/bin/${b}" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort)"
        for n in ${needed}; do
            case "${n}" in
                ld-linux*.so.*|libc.so.*|libm.so.*|libdl.so.*|libpthread.so.*|libstdc++.so.*|libgcc_s.so.*|libexpat.so.*) ;;
                *) fail "bin/${b} needs ${n}" ;;
            esac
        done
        if echo "${needed}" | grep -q '^libexpat'; then
            resolved="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/${b}" | sed -n 's/^[[:space:]]*libexpat\.so[^ ]* => \([^ ]*\).*/\1/p')"
            case "${resolved}" in
                "${M}"/*) ;;
                *) fail "bin/${b} loads libexpat from '${resolved}', not the prefix" ;;
            esac
        fi
    done
    ok "mstlink and mstreg need only the OS's libraries and the prefix's expat"
fi

# The PRM databases are found from the executable (relocatable-prm-db-path.patch).
for b in mstlink mstreg; do
    grep -q -a '/../share/mstflint' "${M}/bin/${b}" \
        || fail "bin/${b} does not look for its PRM databases beside itself"
done
ok "the PRM database path is resolved from the executable"
