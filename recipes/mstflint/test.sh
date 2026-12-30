#!/usr/bin/env bash
# recipes/mstflint/test.sh — check the installed tools without a device, from a copy
# of the prefix moved somewhere else: the version is 4.38.1; mstlink's help lists the
# options the 4.38 fixes are for (cable EEPROM write, module PRBS test mode on the
# host side, NIC test mode, transceiver loopback); mstconfig and mstflint list the
# commands they are used for; the databases are beside the binaries, and mstconfig
# reads its own; and the binaries load nothing but the OS's libraries and the prefix's
# expat and sqlite.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
echo "-- mstflint test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

TOOLS=(mstlink mstreg mstconfig mstflint mstregdump)
for b in "${TOOLS[@]}"; do
    test -x "${P}/bin/${b}" || fail "bin/${b} missing"
done
for t in hca switch gpu; do
    test -f "${P}/share/mstflint/prm_dbs/${t}/ext/register_access_table.adb" \
        || fail "share/mstflint/prm_dbs/${t}/ext/register_access_table.adb missing"
done
for d in host switch; do
    test -s "${P}/share/mstflint/mlxconfig_dbs/mlxconfig_${d}.db" \
        || fail "share/mstflint/mlxconfig_dbs/mlxconfig_${d}.db missing"
done
test -s "${P}/share/mstflint/ConnectX8.csv.xz" || fail "share/mstflint/ConnectX8.csv.xz missing"
ok "${TOOLS[*]} and their databases present"

# Run each check from a copy of the prefix at another path, so nothing can
# come from the directory the package was built in.  Every check reads its text from
# a here-string: with pipefail, `echo "$big" | grep -q` fails when grep stops early.
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved"
cp -Rp "${P}/." "${T}/moved/"
if [[ -d "${CVC_DEPS_PREFIX:-}/lib" ]]; then
    # expat and sqlite, as a consumer's prefix would hold them.
    mkdir -p "${T}/moved/lib"
    cp -Pp "${CVC_DEPS_PREFIX}"/lib/libexpat.so* "${CVC_DEPS_PREFIX}"/lib/libsqlite3.so* \
        "${T}/moved/lib/" 2>/dev/null || true
fi
M="${T}/moved"
run() { env -u LD_LIBRARY_PATH "${M}/bin/$1" "${@:2}"; }

v="$(run mstlink --version 2>&1)" || fail "mstlink --version: ${v}"
echo "    ${v//$'\n'/$'\n'    }"
for b in mstlink mstreg mstconfig mstflint; do
    v="$(run "${b}" --version 2>&1)" || fail "${b} --version: ${v}"
    grep -q 'mstflint 4\.38\.1' <<<"${v}" || fail "${b} --version does not report mstflint 4.38.1"
done
# mstregdump refuses anyone but root before it reads its arguments, so as another user
# this only shows it starts; the version it would print is in the binary.
v="$(run mstregdump --version 2>&1)" || true
case "${v}" in
    *"User is not root"*|*"mstflint 4.38.1"*) ;;
    *) fail "mstregdump --version: ${v}" ;;
esac
grep -q -a -F 'mstflint 4.38.1' "${M}/bin/mstregdump" || fail "bin/mstregdump is not 4.38.1"
ok "${TOOLS[*]} are mstflint 4.38.1"

h="$(run mstlink -h 2>&1)" || true
for opt in '--cable' '--write' '--prbs_select' '--prbs_mode' '--test_mode' '--loopback' '--side' '--state'; do
    grep -q -e "${opt}\b" <<<"${h}" || fail "mstlink -h does not list ${opt}"
done
grep -q 'TRAN(transceiver-level loopback' <<<"${h}" || fail "mstlink -h does not list the TRAN loopback"
ok "mstlink -h lists --cable --write/--prbs_select/--prbs_mode, --test_mode and -l TRAN with --side/--state"

h="$(run mstconfig -h 2>&1)" || fail "mstconfig -h: ${h}"
for opt in '-d|--dev' '-e|--enable_verbosity' '-y|--yes' 'q|query' 'r|reset' 'set ' 'gen_tlvs_file'; do
    grep -q -F -e "${opt}" <<<"${h}" || fail "mstconfig -h does not list ${opt}"
done
h="$(run mstflint -h 2>&1)" || fail "mstflint -h: ${h}"
for opt in '-d|--device' 'query|q'; do
    grep -q -F -e "${opt}" <<<"${h}" || fail "mstflint -h does not list ${opt}"
done
ok "mstconfig -h lists -d, -e, -y, query, set and reset; mstflint -h lists -d and query"

# mstconfig reads its parameter database from the moved copy (gen_tlvs_file needs no
# device), and only from there: with the copy's emptied, it fails even though the
# build prefix still holds one.
( cd "${T}" && run mstconfig gen_tlvs_file tlvs.txt >/dev/null 2>&1 ) \
    || fail "mstconfig gen_tlvs_file failed from the moved prefix"
grep -q '^nv_vpi_link_type ' "${T}/tlvs.txt" || fail "mstconfig gen_tlvs_file lists no nv_vpi_link_type"
: > "${M}/share/mstflint/mlxconfig_dbs/mlxconfig_host.db"
if ( cd "${T}" && run mstconfig gen_tlvs_file tlvs2.txt >/dev/null 2>&1 ); then
    fail "mstconfig read a database other than the moved prefix's"
fi
cp -p "${P}/share/mstflint/mlxconfig_dbs/mlxconfig_host.db" "${M}/share/mstflint/mlxconfig_dbs/"
ok "mstconfig reads mlxconfig_dbs/ beside itself, from a moved prefix"

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) ok "no ELF checks on ${CVC_PLATFORM}"; exit 0 ;;
esac

if command -v readelf >/dev/null 2>&1; then
    for b in "${TOOLS[@]}"; do
        needed="$(readelf -d "${M}/bin/${b}" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort)"
        for n in ${needed}; do
            case "${n}" in
                ld-linux*.so.*|libc.so.*|libm.so.*|libdl.so.*|libpthread.so.*|libstdc++.so.*|libgcc_s.so.*|libexpat.so.*|libsqlite3.so*) ;;
                *) fail "bin/${b} needs ${n}" ;;
            esac
        done
        for lib in libexpat libsqlite3; do
            if grep -q "^${lib}\." <<<"${needed}"; then
                resolved="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/${b}" | sed -n "s/^[[:space:]]*${lib}\.so[^ ]* => \([^ ]*\).*/\1/p")"
                case "${resolved}" in
                    "${M}"/*) ;;
                    *) fail "bin/${b} loads ${lib} from '${resolved}', not the prefix" ;;
                esac
            fi
        done
    done
    readelf -d "${M}/bin/mstconfig" | grep -q 'NEEDED.*\[libsqlite3\.so' \
        || fail "bin/mstconfig does not link the prefix's sqlite"
    ok "the tools need only the OS's libraries and the prefix's expat and sqlite (mstconfig's)"
fi

# Each tool that reads databases finds them from the executable (the patches).
for t in mstlink:/../share/mstflint mstreg:/../share/mstflint \
         mstconfig:/../share/mstflint/mlxconfig_dbs 'mstregdump:%s/../share/mstflint/'; do
    grep -q -a -F -- "${t#*:}" "${M}/bin/${t%%:*}" \
        || fail "bin/${t%%:*} does not look for its databases beside itself"
done
ok "the database paths are resolved from the executable"
