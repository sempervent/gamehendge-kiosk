#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 ]] || { echo 'Run as root on the inference host.'; exit 1; }
name=gamehendge-inference
script=/usr/local/lib/gamehendge/inference.py
url=${INFERENCE_URL:-http://127.0.0.1:8000}
if [[ ${1:-} == remove ]]; then
  systemctl disable --now "$name.timer"
  systemctl stop "$name.service" || true
  rm -f "/etc/systemd/system/$name.timer" "/etc/systemd/system/$name.service"
  systemctl daemon-reload
  echo 'Timer removed. Inference helper and textfiles retained.'
  exit
fi
directory=$(python3 textfile_dir.py)
echo "Exporter directory: $directory"
install -d -m 755 /usr/local/lib/gamehendge
install -m 755 inference.py "$script"
cat > "/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=Collect inference service coverage
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -IB $script --url $url --textfile $directory
TimeoutStartSec=20
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$directory
ProtectHome=yes
PrivateTmp=yes
EOF
cat > "/etc/systemd/system/$name.timer" <<EOF
[Unit]
Description=Refresh inference coverage every two minutes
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
grep '^gamehendge_inference_' "$directory/gamehendge_inference.prom"
