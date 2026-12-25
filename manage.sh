#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 ]] || { echo 'Run via sudo bash manage.sh ACTION'; exit 1; }
root=/opt/gamehendge-console
unit=gamehendge-console.service
launch=/home/kiosk/.config/openbox/autostart
url=http://127.0.0.1:8787
check(){
  curl -fsS --max-time 3 "$url/healthz" | grep -q '0.1.0'
  curl -fsS --max-time 3 "$url/" | grep -q 'Gamehendge Console'
  curl -fsS --max-time 20 "$url/api/status" | python3 -c '
import json,sys
d=json.load(sys.stdin)
for t in d["targets"]:print(t["host"],t["job"],t["state"])
print("Unavailable queries:", d["errors"])
print("Metric groups:",sorted(d["stats"]))
if "targets" in d["errors"] or not any(t["state"]=="up" for t in d["targets"]):
    sys.exit("No usable targets. Check network and Prometheus.")
'
}
case "${1:-help}" in
stage|docker)
  command -v curl >/dev/null
  [[ -f .env ]] && grep -q '^PROMETHEUS_URL=http' .env || { echo 'Create .env from .env.example and set PROMETHEUS_URL.'; exit 1; }
  test -f dist/index.html
  test -f "$launch"
  test -f /home/kiosk/gamehendge/index.html
  if [[ -e $root || -e /etc/systemd/system/$unit ]]; then echo 'Already staged. Use status or rollback first.'; exit 1; fi
  python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",8787))'
  if [[ $1 == docker ]]; then docker compose config -q; docker info >/dev/null; fi
  install -d -m 755 "$root" "$root/dist" "$root/dist/assets"
  install -m 644 local.py telemetry.py server.py inventory.yaml compose.yaml .dockerignore requirements.txt Dockerfile "$root/"
  install -m 600 .env "$root/.env"
  install -m 644 dist/index.html "$root/dist/"
  install -m 644 dist/assets/* "$root/dist/assets/"
  install -m 600 "$launch" "$root/autostart.bak"
  echo "$1" > "$root/mode"
  python3 - "$root" <<'PYLAUNCH'
import pathlib,sys
root=pathlib.Path(sys.argv[1])
content=(root/'autostart.bak').read_text()
old='file:///home/kiosk/gamehendge/index.html'
if content.count(old)!=1:
    sys.exit('Expected one original local dashboard URL; inspect the launcher.')
(root/'console-autostart').write_text(content.replace(old,'http://127.0.0.1:8787/'))
PYLAUNCH
  sh -n "$root/console-autostart"
  if [[ $1 == docker ]]; then
    (cd "$root" && docker compose up -d --build)
  else
    install -m 644 "$unit" "/etc/systemd/system/$unit"
    systemctl daemon-reload
    systemctl enable --now "$unit"
  fi
  for n in {1..20}; do if curl -fsS "$url/healthz" >/dev/null 2>&1; then break; fi; sleep 1; done
  check
  echo 'Staged. Preview before switching.' ;;
status) check ;;
activate)
  check
  cmp -s "$launch" "$root/autostart.bak" || { echo 'Autostart changed. Refusing to overwrite.'; exit 1; }
  sh -n "$root/console-autostart"
  runuser -u kiosk -- sh -c 'set -e; tmp=$(mktemp "$1.XXXXXX"); cat > "$tmp"; chmod 755 "$tmp"; mv -f "$tmp" "$1"' sh "$launch" < "$root/console-autostart"
  echo 'Activated. Restart LightDM when ready.' ;;
rollback)
  test -f "$root/mode"
  if cmp -s "$launch" "$root/console-autostart"; then
    runuser -u kiosk -- sh -c 'set -e; tmp=$(mktemp "$1.XXXXXX"); cat > "$tmp"; chmod 755 "$tmp"; mv -f "$tmp" "$1"' sh "$launch" < "$root/autostart.bak"
  else
    cmp -s "$launch" "$root/autostart.bak" || { echo 'Launcher has local edits. Compare backup before rollback.'; exit 1; }
  fi
  if grep -qx docker "$root/mode"; then
    (cd "$root" && docker compose down)
  else
    systemctl disable --now "$unit"
    rm -f "/etc/systemd/system/$unit"
    systemctl daemon-reload
  fi
  mv "$root" "$root.retired-$(date +%s)"
  echo 'Original launcher restored. Restart LightDM if switched.' ;;
*) echo 'Choose stage (native Python), docker (Compose), status, activate or rollback.'; exit 2 ;;
esac
