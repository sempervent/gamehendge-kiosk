# Integratio operations, 28 December 2026

Production 0.7.1 acceptance is separate from this independent integration work. Live Gatus and BUTTER ingestion stay disabled in production.

## Independent observations

The Operations view distinguishes host reachability, application readiness, application correctness, monitoring-source availability, last successful observation, freshness, verified host identity, conflicting observations, and unverified state.

When Prometheus is unavailable, remaining Gatus or BUTTER evidence stays visible. The fleet is not marked failed merely because the primary metrics source is unavailable. Synthetic outage fixtures remain labeled.

## BUTTER receipts

The kiosk consumes verified observations. It does not execute BUTTER errands or request arbitrary remote commands. `butter.receipt.v1` files are translated to `butter.observation.v1` only after authorization and verification checks. Stale receipts remain last-successful evidence and are not treated as current inventory.

## Backup and storage

Backup existence, successful completion, integrity verification, demonstrated restore, known recovery objective, and independent destination are separate facts. RAID, snapshots, and the new SSD do not establish recoverability.

Tela volume `tela` remains in vendor state `Warning...`. That warning is independent of the 91.3% used-capacity figure. RAID and disk tables are absent.

McGrupp scrub metrics remain absent from Prometheus. The operator later provided a historical scrub observation for pool `icculus`. That observation is not an automatically refreshed collector. Restricted SSH cannot run `zpool` or `zfs`. Operator-mediated read-only verification:

    zpool status -v icculus
    zpool list -v icculus
    zfs list -r icculus
    zpool get all icculus

Do not start a scrub, repair, or storage migration from these findings.
