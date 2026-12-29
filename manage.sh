#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 || ${1:-} == preflight ]] || { echo 'Run via sudo bash manage.sh ACTION'; exit 1; }
root=/opt/gamehendge-console
unit=gamehendge-console.service
launch=/home/kiosk/.config/openbox/autostart
url=http://127.0.0.1:8787
check(){
  curl -fsS --max-time 3 "$url/healthz" | grep -q '0.1.0' || return 1
  curl -fsS --max-time 3 "$url/" | grep -q 'Gamehendge Console' || return 1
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
copy_release(){
  install -d -m 755 "$root/dist" "$root/dist/assets" &&
  install -d -m 755 "$root/runbooks" &&
  install -m 644 local.py telemetry.py stores.py qnap.py server.py ops.py ops_eval.py ops_policy.py ops_resources.py ops_rules.py ops_incidents.py ops_forecast.py ops_runbooks.py ops_time.py ops_maint.py ops_fleet.py ops_gatus.py ops_inventory.py ops_backup.py ops_fixture.py ops_maint_record.py ops_brief.py ops_migration.py ops_handoff.py ops_observe.py ops_compute.py ops-policy.example.json inventory.yaml compose.yaml .dockerignore requirements.txt Dockerfile "$root/" &&
  install -m 644 runbooks/*.json "$root/runbooks/" &&
  install -m 600 .env "$root/.env" &&
  if [[ -f ops-policy.json ]]; then install -m 600 ops-policy.json "$root/ops-policy.json"; fi &&
  install -m 644 dist/assets/* "$root/dist/assets/" &&
  install -m 644 dist/index.html "$root/dist/"
}
validate_release(){
  python3 - <<'PYCONFIG'
import json,pathlib
from urllib.parse import urlsplit
p=pathlib.Path('.env')
if not p.is_file():
    raise SystemExit("Missing .env; configure the private deployment first.")
values={}
for line in p.read_text().splitlines():
    line=line.strip()
    if not line or line.startswith('#'):
        continue
    key,sep,value=line.partition('=')
    if not sep:
        raise SystemExit("Invalid .env assignment")
    value=value.strip()
    if value.startswith("'") and value.endswith("'"):
        value=value[1:-1]
    key=key.strip()
    if key in values:
        raise SystemExit("Duplicate configuration key in .env")
    values[key]=value
url=urlsplit(values.get('PROMETHEUS_URL',''))
if url.scheme not in ('http','https') or not url.hostname:
    raise SystemExit("Set a valid PROMETHEUS_URL.")
if url.hostname.endswith('.invalid'):
    raise SystemExit("Example Prometheus URL in .env. Restore the private configuration first.")
try:
    roles=json.loads(values['HOST_ROLES'])
    targets=json.loads(values['TARGET_INVENTORY'])
except (KeyError, ValueError):
    raise SystemExit("Missing or invalid HOST_ROLES or TARGET_INVENTORY JSON in .env.")
if not isinstance(roles,dict) or not all(isinstance(roles.get(k),str) and roles[k] for k in ('monitor','automation','storage','nas','secondary','ai')):
    raise SystemExit("HOST_ROLES must map all six configured roles.")
if not isinstance(targets,list) or not targets or not all(isinstance(t,dict) and isinstance(t.get('host'),str) and isinstance(t.get('job'),str) and isinstance(t.get('interval'),int) and t['interval']>0 for t in targets):
    raise SystemExit("TARGET_INVENTORY must contain valid targets.")
if len({(t['host'],t['job']) for t in targets})!=len(targets):
    raise SystemExit("Duplicate host/job pairs in inventory.")
examples={k+'-example' for k in ('monitor','automation','storage','nas','secondary','ai')}
if examples.intersection([*roles.values(),*(t['host'] for t in targets)]):
    raise SystemExit("Example host labels in .env. Restore your private host roles and inventory.")
if values.get('ZFS_TIMESTAMP_SOURCE','auto') not in ('auto','combined','dedicated'):
    raise SystemExit('Invalid ZFS_TIMESTAMP_SOURCE.')
for src in ('local.py','telemetry.py','stores.py','qnap.py','server.py','ops.py','ops_eval.py','ops_policy.py','ops_resources.py','ops_rules.py','ops_incidents.py','ops_forecast.py','ops_runbooks.py','ops_time.py','ops_maint.py','ops_fleet.py','ops_gatus.py','ops_inventory.py','ops_backup.py','ops_fixture.py','ops_maint_record.py','ops_brief.py','ops_migration.py','ops_handoff.py','ops_observe.py','ops_compute.py'):
    compile(pathlib.Path(src).read_bytes(),src,'exec')
if not pathlib.Path('dist/index.html').is_file():
    raise SystemExit("Built frontend missing.")
from urllib.request import Request,urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError
request=Request(values['PROMETHEUS_URL'].rstrip('/')+'/api/v1/query',
                data=urlencode({'query':'up','timeout':'5s'}).encode())
try:
    with urlopen(request,timeout=8) as response:
        result=json.load(response)
    if result['status']!='success' or result['data']['resultType']!='vector':
        raise ValueError('Invalid Prometheus response')
    active={(r['metric'].get('host'),r['metric'].get('job')) for r in result['data']['result'] if float(r['value'][1])==1}
except HTTPError as exc:
    raise SystemExit('Prometheus query rejected (HTTP %d). Check endpoint and access.' % exc.code)
except (OSError,KeyError,TypeError,ValueError) as exc:
    raise SystemExit('Prometheus preflight failed (%s). Check URL, routing and API availability.' % type(exc).__name__)
configured={(t['host'],t['job']) for t in targets}
count=len(configured & active)
if not count:
    raise SystemExit('No healthy matching Prometheus targets. Check host and job labels in .env.')
print("Preflight passed. %d/%d configured targets up." % (count,len(configured)))
PYCONFIG
}
wait_ready(){
  local n
  for n in {1..20}; do
    if curl -fsS --max-time 2 "$url/healthz" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}
check_new(){
  check &&
  curl -fsS --max-time 20 "$url/api/status" | python3 -c '
import json,sys
d=json.load(sys.stdin)
if not d.get("roles") or d.get("release") != "0.8.0":
    sys.exit("Expected configured runtime roles and current backend.")
print("Configured runtime verified.")
'
}
case "${1:-help}" in
preflight) validate_release ;;
upgrade)
  validate_release
  [[ -d "$root" && ! -L "$root" && -f "$root/mode" ]] || { echo 'No managed installation found; use stage.'; exit 1; }
  grep -qx stage "$root/mode" || { echo 'In-place upgrade currently supports native systemd installations only.'; exit 1; }
  [[ -f "/etc/systemd/system/$unit" ]] || { echo 'Native unit missing; inspect installation.'; exit 1; }
  systemctl show "$unit" --property=ExecStart --value | grep -Fq "$root/local.py" || { echo 'Unexpected service command; inspect before upgrading.'; exit 1; }
  # Keep the existing launcher byte-for-byte, including any local edits.
  backup=$(mktemp -d /opt/gamehendge-console.upgrade-backup.XXXXXXXX)
  chmod 700 "$backup"
  cp -a "$root" "$backup/install"
  cp -a "/etc/systemd/system/$unit" "$backup/unit"
  cp -a "$launch" "$backup/autostart"
  echo "Backup: $backup"
  systemctl stop "$unit"
  if copy_release && install -m 644 "$unit" "/etc/systemd/system/$unit" && systemctl daemon-reload && systemctl start "$unit" && wait_ready && check_new; then
    echo 'Upgrade complete. Launcher unchanged.'
    if grep -Fq "$url/" "$launch"; then
      echo 'Launcher references console HTTP URL. Reload the existing browser.'
    else
      echo 'Launcher does not reference console HTTP URL; inspect before changing it.'
    fi
  else
    echo 'Upgrade failed. Restoring previous service and files.' >&2
    systemctl stop "$unit" || true
    failed=$(mktemp -d /opt/gamehendge-console.upgrade-failed.XXXXXXXX)
    chmod 700 "$failed"
    mv "$root" "$failed/install"
    cp -a "$backup/install" "$root"
    cp -a "$backup/unit" "/etc/systemd/system/$unit"
    systemctl daemon-reload
    systemctl start "$unit"
    echo "Previous service restored. Failed installation saved in $failed" >&2
    exit 1
  fi ;;
stage|docker)
  command -v curl >/dev/null
  validate_release
  test -f dist/index.html
  test -f "$launch"
  test -f /home/kiosk/gamehendge/index.html
  if [[ -e $root || -e /etc/systemd/system/$unit ]]; then echo 'Already staged. Use status or rollback first.'; exit 1; fi
  python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",8787))'
  if [[ $1 == docker ]]; then docker compose config -q; docker info >/dev/null; fi
  install -d -m 755 "$root" "$root/dist" "$root/dist/assets" "$root/runbooks"
  install -m 644 local.py telemetry.py stores.py qnap.py server.py ops.py ops_eval.py ops_policy.py ops_resources.py ops_rules.py ops_incidents.py ops_forecast.py ops_runbooks.py ops_time.py ops_maint.py ops_fleet.py ops_gatus.py ops_inventory.py ops_backup.py ops_fixture.py ops_maint_record.py ops_brief.py ops_migration.py ops_handoff.py ops_observe.py ops_compute.py ops-policy.example.json inventory.yaml compose.yaml .dockerignore requirements.txt Dockerfile "$root/"
  install -m 644 runbooks/*.json "$root/runbooks/"
  install -m 600 .env "$root/.env"
  if [[ -f ops-policy.json ]]; then install -m 600 ops-policy.json "$root/ops-policy.json"; fi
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
  if cmp -s "$launch" "$root/console-autostart"; then echo 'Already activated.'; exit 0; fi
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
*) echo 'Choose preflight, stage (native Python), docker (Compose), upgrade (native), status, activate or rollback.'; exit 2 ;;
esac
