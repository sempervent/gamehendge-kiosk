# Release 0.7.0 candidate

This is a candidate release on `feat/operational-display-1227`. It is not authorized for production deployment.

## What changed

- Fleet desired state is independent of observed availability and monitoring state.
- Maintenance intent comes from an operator register. Failed scrapes are not planned maintenance.
- Prometheus failure keeps last-known observations with age, preserves incident identity, and does not mark the fleet confirmed down.
- Queue totals count unique incidents. Action categories partition that set. Severity is an overlay.
- Backup evidence states are explicit. Checksums do not prove recoverability. Unavailable Home Assistant backup sensors do not prove Home Assistant is down.
- Scrape-time disagreement is separated from confirmed clock drift. Timezone metadata discrepancies are not treated as proof that the effective timezone is wrong.
- A read-only inventory receipt contract is documented. Synthetic BUTTER and Gatus fixtures are labeled and are not live evidence.

## Preview

Isolated preview listens on `127.0.0.1:8788` with a separate incident database. Production remains on `127.0.0.1:8787`.

Synthetic scenarios use `CONSOLE_FIXTURE=<scenario>` and are labeled on the display.

## Production authorization request

Authorize an in-place production upgrade only after reviewing this candidate. Use `sudo bash manage.sh upgrade` from the authorized checkout. That command backs up the installed application, restarts only the console service, and restores the previous files if verification fails. It preserves `/var/lib/gamehendge-console` incident history.

Do not use `manage.sh rollback` as a routine in-place release rollback. Current `rollback` restores the original kiosk launcher, stops and disables the console unit, and retires `/opt/gamehendge-console`. That is uninstall behavior.

## Deployment prerequisites

- Private `.env` remains mode 600 and uncommitted.
- Private `ops-policy.json` remains root-owned mode 0600 and loaded through systemd credentials.
- Preview incident history must not be copied into production.
- Bertha maintenance blackout remains in force until the operator announces a window.

## Rollback after an authorized upgrade

If an authorized `manage.sh upgrade` fails, the upgrade path restores the previous installation automatically. If a later authorized rollback of application files is required, restore from the upgrade backup directory created by `manage.sh upgrade`, not from `manage.sh rollback`.
