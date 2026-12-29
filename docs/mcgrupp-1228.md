# McGrupp storage evidence, 28 December 2026

Read-only interpretation. Do not run `zpool clear`, `zpool scrub`, `zpool replace`, or any storage repair from this finding.

## Distinctions

- Pool operating state: `icculus` is ONLINE.
- RAID redundancy: RAIDZ1, four members, all ONLINE.
- Known data integrity: operator `zpool status` reported no known data errors. The last completed scrub repaired 0 B with 0 errors.
- Device warnings: vendor-independent ZFS warning `ZFS-8000-9P`. OpenZFS describes this as a device that experienced uncorrectable errors in a replicated configuration. ZFS attempted repair. The pool can remain ONLINE. Future errors may still matter.
- Historical errors: member `wwn-0x5000cca267db2e14` has ZFS READ 0, WRITE 0, CKSUM 8, and SMART UDMA CRC 143. Reallocated, pending, and offline uncorrectable sectors are 0. SMART health currently passes.
- Current error growth: collector checksum increase was 0 over 24 hours and 7 days. CRC increase was 0 over 7 days. Stable historical counters are not proof that the device is healthy.
- Scrub outcome and age: operator-provided last completed scrub finished December 14, 2026, 07:57:51. Timezone was not independently known. Duration 1 day 7 hours 33 minutes 49 seconds. This is historical operator evidence, not an automatically refreshed collector.
- Independent backup and restore evidence: still absent. RAIDZ1, snapshots, and a clean scrub do not establish recoverability.

The pool is operational and has a historical device-error warning. ONLINE is not complete health. ONLINE with historical counters is also not current corruption or failure.

## Capacity

Raw pool capacity and dataset usable capacity are distinct. Do not add them.

Operator and live collector figures at this review:

| Measurement | Value | Meaning |
| --- | ---: | --- |
| Raw pool size | 36.2 TiB | Pool capacity, including RAIDZ parity |
| Raw pool allocated | 28.8 TiB | Allocated pool space |
| Raw pool free | 7.40 TiB | Unallocated pool space |
| Pool capacity | about 79.6% | Allocated / raw size |
| Root dataset used | 21.0 TiB | Dataset used space |
| Root dataset available | 4.56 TiB | Shared dataset available space |
| Fragmentation | 20% | Operator-reported pool fragmentation |

Dataset available space is shared and is not additive with raw pool free space.

## Live collector corroboration

Prometheus still publishes pool ONLINE, raidz1-0, four ONLINE members, checksum 8 on `wwn-0x5000cca267db2e14`, and CRC 143. SMART power-on hours remain 64624. Operator temperature was 31 C; a later collector sample was 32 C. Restricted SSH still cannot run `zpool` or `zfs`. Scrub metrics remain absent from Prometheus.

## Automated read-only scrub-coverage proposal

Do not install this collector or start a scrub without separate authorization.

1. Keep collection read-only: `zpool status -P` and `zpool list`. Do not call `zpool scrub`, `zpool clear`, or `zpool replace`.
2. Parse the `scan:` line for last completed scrub kind, repaired bytes, duration, error count, and local finish time.
3. Preserve timezone uncertainty unless the host timezone is independently known.
4. Publish `gamehendge_kiosk_pool_scan_state`, `gamehendge_kiosk_pool_scan_errors`, and known-data-error presence through the existing textfile collector.
5. Treat a missing scan series as coverage absence, not as a successful recent scrub.
6. Keep operator-provided scrub observations labeled with provenance `operator-observation` until the collector refreshes them.
7. Surface scrub age separately from pool ONLINE state, checksum counters, and backup evidence.

The candidate source in `monitoring/zfs_inventory.py` can parse a completed scrub line. McGrupp still runs the previously installed collector. This review did not copy or install that source.

## Recommended operator actions

- Inspect the physical path and SMART history for `wwn-0x5000cca267db2e14`.
- Confirm independent backup and restore evidence before any replacement planning.
- Do not clear historical counters merely to silence `ZFS-8000-9P`.
- Do not start a scrub from the kiosk.
