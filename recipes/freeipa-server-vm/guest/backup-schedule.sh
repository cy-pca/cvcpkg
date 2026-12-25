#!/usr/bin/env bash
# Install a systemd timer on this IPA server that runs freeipa-vm-backup.
# freeipa-vm sends this script with BACKUP_SCRIPT (the contents of backup.sh).
#   CALENDAR  systemd OnCalendar= (default *-*-* 03:15:00)
#   KEEP      full backups kept on the server (default 7)
# The off-host copy is the controller's job: `freeipa-vm pull-backups` (see the
# runbook for its timer); this server never pushes its keys anywhere.
set -euo pipefail
: "${BACKUP_SCRIPT:?}"
CALENDAR=${CALENDAR:-*-*-* 03:15:00} KEEP=${KEEP:-7}
printf '%s\n' "$BACKUP_SCRIPT" >/usr/local/sbin/freeipa-vm-backup
chmod 0700 /usr/local/sbin/freeipa-vm-backup
cat >/etc/systemd/system/freeipa-backup.service <<EOF
[Unit]
Description=Full FreeIPA backup (ipa-backup), pruned to the newest $KEEP
After=ipa.service

[Service]
Type=oneshot
Environment=KEEP=$KEEP
ExecStart=/usr/local/sbin/freeipa-vm-backup
EOF
cat >/etc/systemd/system/freeipa-backup.timer <<EOF
[Unit]
Description=Daily full FreeIPA backup

[Timer]
OnCalendar=$CALENDAR
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now freeipa-backup.timer
systemctl list-timers freeipa-backup.timer --no-pager --no-legend
