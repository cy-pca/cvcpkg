#!/usr/bin/env bash
# Check FreeIPA as an LDAP application sees it: bind over LDAPS with a system
# account, verifying the server's certificate against the IPA CA and its name,
# then find a user and the groups it is in through memberOf.  Runs as root on
# the application's machine (or any client).  freeipa-vm sends it with:
#   SERVER BIND_DN BASE_DN   the server's FQDN, the bind DN, the base DN
#   CHECK_USER               a uid to look up (empty: the first user with a group besides ipausers)
#   HOSTS_LINES              "ip fqdn short;..." added to /etc/hosts if the names do not resolve
#   CA_PEM                   the IPA CA certificate
#   BIND_PW                  the bind password, in /run/freeipa-vm/secrets.env
set -euo pipefail
: "${SERVER:?}" "${BIND_DN:?}" "${BASE_DN:?}" "${CA_PEM:?}"
CHECK_USER=${CHECK_USER:-} HOSTS_LINES=${HOSTS_LINES:-}
log() { printf '[ldap-check %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
S=/run/freeipa-vm/secrets.env
# shellcheck source=/dev/null
. "$S"
rm -f "$S"
: "${BIND_PW:?}"

if ! command -v ldapsearch >/dev/null; then
    # shellcheck source=/dev/null
    . /etc/os-release
    case " $ID ${ID_LIKE:-} " in
        *" debian "*|*" ubuntu "*) DEBIAN_FRONTEND=noninteractive apt-get -qq -y install ldap-utils >/dev/null ;;
        *) dnf -y -q install openldap-clients ;;
    esac
fi
if ! getent hosts "$SERVER" >/dev/null && [ -n "$HOSTS_LINES" ]; then
    IFS=';' read -r -a lines <<<"$HOSTS_LINES"
    for l in "${lines[@]}"; do printf '%s\n' "$l" >>/etc/hosts; done
    log "added the servers to /etc/hosts"
fi
d=$(mktemp -d /run/freeipa-vm-ldap.XXXXXX)
trap 'rm -rf "$d"' EXIT
printf '%s\n' "$CA_PEM" >"$d/ca.crt"
(umask 077 && printf '%s' "$BIND_PW" >"$d/pw")
unset BIND_PW
export LDAPTLS_CACERT="$d/ca.crt" LDAPTLS_REQCERT=demand
uri="ldaps://$SERVER:636"
log "bind to $uri as $BIND_DN (certificate checked against the IPA CA and $SERVER)"
ldapwhoami -x -H "$uri" -D "$BIND_DN" -y "$d/pw"
users="cn=users,cn=accounts,$BASE_DN"
groups="cn=groups,cn=accounts,$BASE_DN"
if [ -z "$CHECK_USER" ]; then
    CHECK_USER=$(ldapsearch -LLL -x -o ldif-wrap=no -H "$uri" -D "$BIND_DN" -y "$d/pw" -b "$users" \
        "(&(objectClass=posixAccount)(memberOf=*)(!(uid=admin)))" uid memberOf \
        | awk '/^dn: /{u=""} /^uid: /{u=$2} !f && /^memberOf: cn=/ && $0 !~ /cn=ipausers,/ && u!="" {print u; f=1}')
    [ -n "$CHECK_USER" ] || { log "no user with a group besides ipausers to check"; exit 1; }
fi
log "user $CHECK_USER under $users, with memberOf:"
out=$(ldapsearch -LLL -x -o ldif-wrap=no -H "$uri" -D "$BIND_DN" -y "$d/pw" -b "$users" "(uid=$CHECK_USER)" dn memberOf)
printf '%s\n' "$out"
total=$(sed -n 's/^memberOf: //p' <<<"$out" | grep -c . || true)
[ "$total" -gt 0 ] || { log "FAIL: $CHECK_USER has no memberOf"; exit 1; }
n=0
while IFS= read -r g; do
    case "$g" in *",$groups") ;; *) continue ;; esac
    if ldapsearch -LLL -x -H "$uri" -D "$BIND_DN" -y "$d/pw" -b "$g" -s base "(objectClass=groupOfNames)" dn \
        </dev/null | grep -q '^dn:'; then
        n=$((n + 1))
    fi
done < <(sed -n 's/^memberOf: //p' <<<"$out")
log "PASS: bound as $BIND_DN; $CHECK_USER is in $total group(s) by memberOf, $n of them groupOfNames entries under $groups"
