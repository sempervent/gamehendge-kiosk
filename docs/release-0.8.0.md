# Release 0.8.0 candidate

This is a candidate. It is not accepted for production. Production remains 0.7.1 until a later authorized upgrade.

## What the candidate adds

- Restricted Gatus receipt publication and validation
- Independent observation view for the 1280 × 400 display
- Verified BUTTER receipt mapping, including `butter.receipt.v1` translation
- Explicit source-conflict and stale-receipt handling
- Backup inventory distinctions for existence, completion, integrity, restore, recovery objective, and independent destination
- Heimdall pilot procedure that refuses an unmounted destination SSD
- Capacity-weighted fleet CPU and memory gauges on Overview
- Dedicated Compute view with coverage, headroom, host contribution, and per-host thermal, CPU, storage, and memory constraints
- Explicit `PARTIAL` and `UNKNOWN` states when telemetry is incomplete
- Storage summaries that keep ONLINE distinct from complete health when historical device-error evidence is present

## Acceptance requirements

Release acceptance requires live integration evidence:

- Production 0.7.1 remains isolated from live Gatus and BUTTER ingestion
- Independent Gatus observations remain fresh in preview
- Verified BUTTER receipts are accepted only after provenance, schema, authorization, identity, and capability-specific freshness checks
- Conflicting evidence is shown rather than silently resolved
- Remaining monitoring evidence stays useful when Prometheus is unavailable

Source code alone is not acceptance.

## Production upgrade

Do not upgrade production to 0.8.0 under the current directive.

When a later authorization exists, use the established in-place mechanism from the canonical checkout that holds the private `.env`:

    git pull --ff-only
    bash manage.sh preflight
    sudo bash manage.sh upgrade

That future upgrade must preserve `/var/lib/gamehendge-console` incident history and must leave live ingestion disabled until the handoff is accepted.

## Rollback

If a later authorized upgrade fails, `manage.sh upgrade` restores the previous installation automatically. Do not copy preview incident databases into production.
