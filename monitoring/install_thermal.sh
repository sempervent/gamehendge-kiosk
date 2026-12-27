#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 ]] || { echo 'Run as root on a monitored Linux host.'; exit 1; }
name=gamehendge-thermal
script=/usr/local/lib/gamehendge/thermal_throttle.py
if [[ ${1:-} == remove ]]; then
  systemctl disable --now "$name.timer"
  systemctl stop "$name.service" || true
  rm -f "/etc/systemd/system/$name.timer" "/etc/systemd/system/$name.service"
  systemctl daemon-reload
  echo 'Timer removed. Thermal helper and textfiles retained.'
  exit
fi
directory=$(python3 textfile_dir.py)
echo "Exporter directory: $directory"
install -d -m 755 /usr/local/lib/gamehendge
install -m 755 thermal_throttle.py "$script"
cat > "/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=Collect CPU throttle duration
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
Description=Refresh CPU throttle duration every two minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=2min
AccuracySec=10s
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now "$name.timer"
systemctl start "$name.service"
grep '^gamehendge_cpu_' "$directory/gamehendge_thermal_throttle.prom"
