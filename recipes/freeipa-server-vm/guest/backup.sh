#!/usr/bin/env bash
# freeipa-vm-backup: a full ipa-backup on this server, then prune old ones.
# Runs as root on an IPA server, from the freeipa-backup.timer or from
# `freeipa-vm backup` over SSH.  A full backup stops the IPA services for a minute
# or two (on a deployment with a replica, back up the replica).  The archive
# holds the CA's and Kerberos' private keys: treat it like the keys themselves.
#   KEEP   how many full backups to keep here (default 7)
# Prints the new backup's directory name on its last line.
set -euo pipefail
KEEP=${KEEP:-7}
out=$(ipa-backup 2>&1) || { printf '%s\n' "$out" >&2; exit 1; }
printf '%s\n' "$out" | tail -n 3 >&2
dir=$(printf '%s\n' "$out" | sed -n 's|.*Backed up to /var/lib/ipa/backup/\(ipa-full-[^ ]*\).*|\1|p' | tail -n 1)
[ -n "$dir" ] || { echo "could not find the backup directory in ipa-backup's output" >&2; exit 1; }
cd /var/lib/ipa/backup
# shellcheck disable=SC2012  # backup names are ipa-full-<date>
mapfile -t old < <(ls -1d ipa-full-* 2>/dev/null | sort | head -n -"$KEEP")
for d in "${old[@]}"; do rm -rf -- "$d"; done
printf '%s\n' "$dir"
