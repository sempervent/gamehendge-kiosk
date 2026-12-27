#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 ]] || { echo 'Run as root on a monitored Linux host.'; exit 1; }
name=gamehendge-timezone
script=/usr/local/lib/gamehendge/timezone.py
if [[ ${1:-} == remove ]]; then
  systemctl disable --now "$name.timer"
  systemctl stop "$name.service" || true
  rm -f "/etc/systemd/system/$name.timer" "/etc/systemd/system/$name.service"
  systemctl daemon-reload
  echo 'Timer removed. Timezone helper and textfiles retained.'
  exit
fi
directory=$(python3 textfile_dir.py)
echo "Exporter directory: $directory"
install -d -m 755 /usr/local/lib/gamehendge
install -m 755 timezone.py "$script"
cat > "/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=Collect host timezone inventory
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -IB $script --textfile $directory
TimeoutStartSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$directory
ProtectHome=yes
PrivateTmp=yes
EOF
cat > "/etc/systemd/system/$name.timer" <<EOF
[Unit]
Description=Refresh timezone inventory every five minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=15s
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now "$name.timer"
systemctl start "$name.service"
grep '^gamehendge_timezone_' "$directory/gamehendge_timezone.prom"
