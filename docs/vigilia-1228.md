# Vigilia operations, 28 December 2026

This work is independent of the accepted 0.7.1 production candidate. Production remains 0.7.0 until the operator performs the interactive upgrade. Live Gatus and BUTTER ingestion stay disabled in production.

## Independent monitoring

Gatus `v5.38.0` is running on Errand Wolfe from index digest `sha256:085ed63da963728965d00a3c78aa6167e3bf135218485b893201758e079e8415`. The container binds `127.0.0.1:8080` because no authorized LAN firewall restriction exists. Isolated preview may ingest a fetched `gamehendge.gatus.v1` file. Production does not.

Host and service checks are not application correctness. The OleSteamy console remains loopback-only, so console health is unverified by Gatus.

## Interpreted states

Fixtures distinguish:

- Bertha online and Prometheus online
- Bertha online and Prometheus unavailable
- Bertha unreachable
- Bertha intentionally offline
- Gatus unavailable
- Observations stale
- Application health unverified

Missing Gatus observations are independent-monitor absence. They are not proof that Bertha is down.

## Capacity trends

A large absolute free-space loss is not classified as flat merely because the percentage of a large volume is small. Exhaustion forecasts remain estimates and state their assumptions.

## Migration and backup

Heimdall is the planned first application migration pilot. Intended destination configuration is not completion evidence. Original data remains retained. Backup restore evidence is currently missing for every inventoried asset.

## Tela

Volume `tela` is 91.3% used with vendor state `Warning...`. Free space is about 9.88 TiB after converting the QNAP KiB series. Over 78 hours, free space fell by 59.7 GiB. The used-capacity trend is increasing, the absolute window change is significant, and the relative daily change is only about 0.012% of volume size. The previous flat classification dismissed that absolute loss.

A linear exhaustion estimate from this window is about 800 days if the 12.7 GiB/day used-capacity increase continues and no workload changes. Confidence is moderate: the window is 78 hours, consumers are not fully inventoried, and the vendor warning cause is unknown.

SNMP reports volume size, free space, and warning state. RAID and disk tables are absent. HTTP management on port 80 is not available from this path. Inspect the QNAP interface for the warning cause, storage pool status, disk health, snapshot usage, and recycle-bin usage. Do not infer the warning cause from capacity alone.

Visible CIFS names include films, series, games, roms, books, comics, `@Recently-Snapshot`, and `@Recycle`. Those names are not a complete consumer inventory.

## McGrupp

Pool `icculus` is ONLINE, raidz1, four members. Size is 36.25 TiB, allocated 79.6%. Dataset visibility currently exposes the root dataset `icculus` only. All four devices report ONLINE, SMART health passed, zero reallocated, pending, and uncorrectable sectors. Disk `wwn-0x5000cca267db2e14` still has historical checksum 8 and CRC 143. Those counters did not increase over 24 hours or 7 days.

ZFS collector success was about 79 seconds old at observation. SMART collector success was about 304 seconds old. Scrub metrics are absent. Restricted SSH cannot run `zpool` or `zfs`. Operator-mediated read-only verification:

    zpool status -v icculus
    zpool list -v icculus
    zfs list -r icculus
    smartctl -A /dev/disk/by-id/wwn-0x5000cca267db2e14

Do not start a scrub from this finding.

