# Release 0.7.0

This release publishes the operational display candidate from `feat/operational-display-1227`.

## What changed

- Fleet desired state is independent of observed availability and monitoring state.
- Maintenance intent comes from an operator register. Failed scrapes are not planned maintenance.
- Prometheus failure keeps last-known observations with age, preserves incident identity, and does not mark the fleet confirmed down.
- Queue totals count unique incidents. Action categories partition that set. Severity is an overlay. The header Queue count is that unique total.
- Backup evidence states are explicit. Checksums do not prove recoverability. Unavailable Home Assistant backup sensors do not prove Home Assistant is down.
- Scrape-time disagreement is separated from confirmed clock drift. Timezone metadata discrepancies are not treated as proof that the effective timezone is wrong.
- A read-only inventory receipt contract is documented. Synthetic BUTTER and Gatus fixtures are labeled and are not live evidence.

## Preview

Isolated preview listens on `127.0.0.1:8788` with a separate incident database. Production remains on `127.0.0.1:8787` until an authorized in-place upgrade.

Synthetic scenarios use `CONSOLE_FIXTURE=<scenario>` and are labeled on the display.

## Production upgrade

Use the established in-place mechanism from the canonical checkout that holds the private `.env`:

    git pull --ff-only
    bash manage.sh preflight
    sudo bash manage.sh upgrade

`manage.sh upgrade` backs up the installed application, unit and launcher, restarts only the console service, verifies release `0.7.0`, and restores the previous files if verification fails. It preserves `/var/lib/gamehendge-console` incident history. It does not copy preview incident databases.

Reload the existing Chromium session after a successful upgrade. Do not restart LightDM unless the launcher itself changed.

## Deployment prerequisites

- Private `.env` remains mode 600 and uncommitted.
- Private `ops-policy.json` remains root-owned mode 0600 and loaded through systemd credentials.
- Preview incident history must not be copied into production.
- Production systemd uses `ProtectHome=yes`. A maintenance register in `~/.local/state/gamehendge-console/maintenance.json` is visible to an operator preview, not to the DynamicUser production service. Production maintenance intent belongs in private policy `maintenanceRegister` or a later systemd credential.

## Rollback after an authorized upgrade

If `manage.sh upgrade` fails, the upgrade path restores the previous installation automatically.

If a later authorized rollback of application files is required, restore from the upgrade backup directory created by `manage.sh upgrade`:

    sudo systemctl stop gamehendge-console.service
    sudo rm -rf /opt/gamehendge-console
    sudo cp -a /opt/gamehendge-console.upgrade-backup.XXXXXXXX/install /opt/gamehendge-console
    sudo cp -a /opt/gamehendge-console.upgrade-backup.XXXXXXXX/unit /etc/systemd/system/gamehendge-console.service
    sudo systemctl daemon-reload
    sudo systemctl start gamehendge-console.service

Replace `XXXXXXXX` with the actual backup suffix printed by the upgrade. Do not copy or replace `/var/lib/gamehendge-console`.

Do not use `manage.sh rollback` as a routine in-place release rollback. Current `rollback` restores the original kiosk launcher, stops and disables the console unit, and retires `/opt/gamehendge-console`. That is uninstall behavior.

Check incident database compatibility before reverting application code. If compatibility is uncertain, stop and request operator review rather than destroying operational history.
