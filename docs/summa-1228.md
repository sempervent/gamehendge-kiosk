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

## Release

Do not merge or deploy 0.8.0 until release acceptance conditions are met. See [release 0.8.0 candidate](release-0.8.0.md) and [compute aggregation](compute-aggregation.md).
