#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID -eq 0 ]] || { echo "Run with sudo"; exit 1; }
dir=${1:-}
if [[ -z "$dir" ]]; then
  dir=$(python3 - <<'PY'
import pathlib
paths=set()
for p in pathlib.Path('/proc').glob('[0-9]*/cmdline'):
    try:
        args=p.read_bytes().decode().split('\0')
    except (OSError,UnicodeError):
        continue
    if pathlib.Path(args[0]).name not in ('node_exporter','prometheus-node-exporter'):
        continue
    for i,arg in enumerate(args):
        if arg.startswith('--collector.textfile.directory='):
            paths.add(arg.split('=',1)[1])
        elif arg=='--collector.textfile.directory':
            paths.add(args[i+1])
if len(paths)==1:
    print(paths.pop())
PY
)
fi
[[ "$dir" =~ ^/[a-zA-Z0-9_./-]+$ && -d "$dir" ]] || { echo "Pass the host path of the existing node exporter textfile directory as argument 1."; exit 1; }
python3 -I zfs_inventory.py >/dev/null
install -Dm755 zfs_inventory.py /usr/local/libexec/gamehendge-kiosk-zfs
install -Dm755 smart_inventory.py /usr/local/libexec/gamehendge-kiosk-smart
cat >/etc/systemd/system/gamehendge-kiosk-zfs.service <<UNIT
[Unit]
Description=Read ZFS inventory for Gamehendge
[Service]
Type=oneshot
Environment=PATH=/usr/sbin:/usr/bin:/sbin:/bin
ExecStart=/usr/bin/python3 -I /usr/local/libexec/gamehendge-kiosk-zfs $dir
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$dir
PrivateTmp=yes
UNIT
cat >/etc/systemd/system/gamehendge-kiosk-zfs.timer <<'UNIT'
[Unit]
Description=Refresh Gamehendge ZFS inventory
[Timer]
OnBootSec=1min
OnUnitActiveSec=2min
[Install]
WantedBy=timers.target
UNIT
cat >/etc/systemd/system/gamehendge-kiosk-smart.service <<UNIT
[Unit]
Description=Read SMART inventory for Gamehendge ZFS members
[Service]
Type=oneshot
Environment=PATH=/usr/sbin:/usr/bin:/sbin:/bin
ExecStart=/usr/bin/python3 -I /usr/local/libexec/gamehendge-kiosk-smart $dir
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$dir
PrivateTmp=yes
UNIT
cat >/etc/systemd/system/gamehendge-kiosk-smart.timer <<'UNIT'
[Unit]
Description=Refresh Gamehendge SMART inventory
[Timer]
OnBootSec=90s
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl start gamehendge-kiosk-zfs.service
systemctl enable --now gamehendge-kiosk-zfs.timer
if python3 -I smart_inventory.py >/dev/null; then
  systemctl start gamehendge-kiosk-smart.service
  systemctl enable --now gamehendge-kiosk-smart.timer
  echo "Published $dir/gamehendge_kiosk_zfs.prom and $dir/gamehendge_kiosk_smart.prom"
else
  echo "Published $dir/gamehendge_kiosk_zfs.prom"
  echo "SMART helper dry-run failed; ZFS inventory remains independent."
fi
