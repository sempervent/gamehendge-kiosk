# Release 0.8.0

This is the display release for fleet CPU and memory gauges. Production independent receipt ingestion remains disabled.

A separate 0.7.2 extraction was evaluated and rejected. Fleet gauges, the Compute view, storage-health corrections, maintenance reconciliation, `manage.sh` packaging, and the Gatus/BUTTER adapters already share one candidate. Splitting that candidate would duplicate commits and risk regressing accepted display work.

## What this release adds

- Capacity-weighted fleet CPU and memory gauges on Overview
- Dedicated Compute view with coverage, headroom, host contribution, top consumers, and per-host thermal, CPU, storage, and memory constraints
- Explicit observed-cohort `COMPLETE` coverage, distinct from installed inventory and physical Gamehendge inventory
- Storage summaries that keep ONLINE distinct from complete health when historical device-error evidence is present
- Operator-confirmed Bertha maintenance recorded as recovery-verification
- Restricted Gatus receipt publication and validation, unused by production until handoff acceptance
- BUTTER receipt mapping that rejects unsigned live `verification_status` assertions
- Backup inventory distinctions and a `backup.status` contract for later authenticated evidence

## Production boundary

- Production `.env` does not set `GATUS_OBSERVATIONS` or `INVENTORY_RECEIPTS`
- Live Gatus and BUTTER ingestion stay fail-closed when those paths are unset
- The kiosk remains loopback-bound on OleSteamy
- Gatus remains loopback-bound on Errand Wolfe
- No new credential is required for this display upgrade
- The production privilege boundary is unchanged
- The kiosk does not hold an HMAC signing key and has no execution authority

Unsigned arbitrary `verification_status=passed` documents are not trusted live observations. Collector verification remains outside the kiosk. Unattended production ingestion stays disabled until deployment acceptance is explicitly completed.

## Production upgrade

Use the established in-place mechanism from the canonical checkout that holds the private `.env`:

    git pull --ff-only
    bash manage.sh preflight
    sudo bash manage.sh upgrade

`manage.sh upgrade` backs up the installed application, unit and launcher, restarts only the console service, verifies release `0.8.0`, and restores the previous files if verification fails. It preserves `/var/lib/gamehendge-console` incident history. It does not copy preview incident databases.

Leave `GATUS_OBSERVATIONS` and `INVENTORY_RECEIPTS` unset.

Reload the existing Chromium session after a successful upgrade. Do not restart LightDM unless the launcher itself changed.

The production checkout is `/home/sempervent/dev/gamehendge-kisok`. It holds the private `.env`.

## Rollback

If `manage.sh upgrade` fails, the upgrade path restores the previous installation automatically. Do not copy preview incident databases into production.
