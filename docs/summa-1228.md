# SUMMA operations

GH-DASH-1228D prepares fleet CPU and memory gauges for the 0.8.0 candidate. Production remains 0.7.1.

## Preview

The isolated preview remains on `127.0.0.1:8788`. Production stays on `127.0.0.1:8787`.

Live Gatus and BUTTER ingestion stay disabled in production.

## Receipt freshness

The kiosk derives current versus last-successful from the observation timestamp and the jointly agreed capability windows:

- `system.identity` and `host.inventory`: current for 7200 seconds
- `host.health` and `time.status`: current for 1800 seconds

The 60-second producer window remains the live remote receipt verification limit. It is not used to hide or force kiosk display staleness. Last successful observations remain visible as stale. Inventory `cpu_count` and `mem_total_kib` are installed capacity, not live utilization. Prometheus remains the utilization source.

Gatus remains independent of Bertha Prometheus, loopback-bound on Wolfe, and current for 300 seconds. Preview refreshes of Gatus statuses are operator-mediated unless a permanent authenticated handoff is commissioned. Unsigned JSON is not trusted as production provenance.

## BUTTER envelope contract

BUTTER canonical main is `f9bcac8d49d809cad63464541171453d06d6b017`. The authenticated envelope contract is `butter.envelope.v1`.

Server-side credential revocation passed. The dedicated observation credential was removed and fresh restricted SSH authentication was rejected. BUTTER-1228D-CLOSEOUT later recorded operator restoration and successful post-restoration inventory, health, and time observations.

Authenticated envelopes and collector-verified provenance must replace the earlier unsigned observation assertion model before unattended production acceptance. The kiosk still accepts unsigned `verification_status=passed` documents. Isolated preview therefore depends on collector verification before publication. The kiosk does not hold the preview HMAC key. Production ingestion remains disabled.

## Supplemental operator evidence

- Bertha physical cooling maintenance is operator-confirmed. Thermal remediation effectiveness is not established. See [Bertha thermal](bertha-thermal-1228.md).
- McGrupp pool `icculus` is ONLINE with historical device-error warning `ZFS-8000-9P`. See [McGrupp storage](mcgrupp-1228.md).
- Tela firmware, WARNING cause, and RAID health remain unconfirmed. See [Tela inspection](tela-1228.md).

## Compute

Overview FLEET CPU and FLEET MEMORY gauges remain capacity-weighted and coverage-aware. Missing host utilization is not filled with zero. Compute shows distribution, coverage, headroom, and per-host thermal, CPU, storage, and memory constraints. Aggregate headroom does not clear an individual host constraint.

## Release

The display release path is documented in [release 0.8.0](release-0.8.0.md). Production remains 0.7.1 until the operator performs the authorized upgrade. Independent production ingestion remains disabled. See [compute aggregation](compute-aggregation.md) and [CONSOLIDATIO operations](consolidatio-1228e.md).
