# Release 0.7.1

This release publishes the rack presentation and operational reliability candidate from `feat/praesidium-1228`. It is not a commissioned live Gatus or BUTTER deployment.

## What changed

- Incident detail answers what happened, where, why it matters, how it is known, what to do, and how to verify recovery.
- Findings carry an operational classification so missing coverage is not presented as a host failure.
- Storage opens on a known-store overview. Physical pool or volume capacity is not added to dataset, share or bind-mount views of the same data.
- Scrapes fit the 1280 × 400 rack display without a secondary findings banner.
- Gatus interpretation distinguishes host reachability from Prometheus readiness. Fixtures remain labeled and uncommissioned.
- Inventory receipts reject replayed receipt identifiers. Live BUTTER ingestion stays disabled.
- Storage overview lists every known store on the 1280 × 400 rack display and formats used capacity separately from utilization.
- GitHub Actions run backend tests, frontend tests, the production build, contract checks, and secret hygiene.

The candidate includes the tested inert adapter work from pull request 8. Live receipt ingestion remains disabled by default. No production credentials are installed. Fixtures are not represented as live infrastructure evidence. Contract validation remains enforced and fails closed.

## Preview

Isolated preview listens on `127.0.0.1:8788` with a separate incident database. Production remains on `127.0.0.1:8787` until an authorized in-place upgrade.

## Production upgrade

Use the established in-place mechanism from the canonical checkout that holds the private `.env`:

    git pull --ff-only
    bash manage.sh preflight
    sudo bash manage.sh upgrade

`manage.sh upgrade` backs up the installed application, unit and launcher, restarts only the console service, verifies release `0.7.1`, and restores the previous files if verification fails. It preserves `/var/lib/gamehendge-console` incident history. It does not copy preview incident databases.

Reload the existing Chromium session after a successful upgrade. Do not restart LightDM unless the launcher itself changed.

The production checkout is `/home/sempervent/dev/gamehendge-kisok`. It holds the private `.env`. Do not copy preview incident databases into production.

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

## Deployment prerequisites

- Private `.env` remains mode 600 and uncommitted.
- Private `ops-policy.json` remains root-owned mode 0600 and loaded through systemd credentials.
- Preview incident history must not be copied into production.
- Live Gatus and BUTTER ingestion stay disabled until a later accepted integration release.
