#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 ]] || { echo 'Run as root on a monitored Linux host.'; exit 1; }
name=gamehendge-auth
script=/usr/local/lib/gamehendge/evidence.py
if [[ ${1:-} == remove ]]; then
  systemctl disable --now "$name.timer"
  systemctl stop "$name.service" || true
  rm -f "/etc/systemd/system/$name.timer" "/etc/systemd/system/$name.service"
  systemctl daemon-reload
  echo 'Timer removed. Evidence helper and textfiles retained for backup jobs.'
  exit
fi
directory=$(python3 textfile_dir.py)
echo "Exporter directory: $directory"
install -d -m 755 /usr/local/lib/gamehendge
install -m 755 evidence.py "$script"
if [[ ${1:-} == hooks ]]; then exit 0; fi
cat > "/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=Aggregate recent SSH authentication results
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -IB $script auth $directory
TimeoutStartSec=45
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$directory
ProtectHome=yes
PrivateTmp=yes
EOF
cat > "/etc/systemd/system/$name.timer" <<EOF
[Unit]
Description=Refresh SSH counters every two minutes
[Timer]
OnBootSec=16min
OnUnitActiveSec=2min
AccuracySec=10s
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now "$name.timer"
systemctl start "$name.service"
grep '^gamehendge_' "$directory/gamehendge_auth.prom"
