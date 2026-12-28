# Backup and recovery evidence inventory

Read-only inventory. No backup job was executed and no sensitive data was transferred.

Redundancy, snapshots, synchronization, RAID, and a migrated copy are not a demonstrated recoverable backup.

| Asset | Backup required | Policy known | Last success known | Integrity known | Restore test known | Destination known | Independent | Coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| OleSteamy kiosk configuration | yes | no | no | no | no | no | no | missing |
| Bertha Compose configuration | yes | no | no | no | no | no | no | missing |
| Bertha application data | yes | no | no | no | no | no | no | missing |
| Bertha Docker named volumes | yes | no | no | no | no | no | no | missing |
| Prometheus configuration and data | yes | no | no | no | no | no | no | missing |
| McGrupp datasets | yes | no | no | no | no | no | no | missing |
| Tela critical data | yes | no | no | no | no | no | no | missing |
| Home Assistant | yes | no | no | no | no | no | no | missing |
| Pi-hole configuration | yes | no | no | no | no | no | no | missing |
| BUTTER operational configuration | yes | no | no | no | no | no | no | missing |

Home Assistant backup sensors are present. `sensor.backup_backup_manager_state` is available. Last successful backup, last attempt, next schedule, and backup size sensors are unavailable. Unavailable sensors are not a completed backup.

Prometheus currently exposes no `gamehendge_backup_*` or restore verification series.

## Prioritized collection plan

1. Record whether each asset is required to be recoverable, and where an independent copy would live.
2. Collect last successful backup timestamps without executing a new job.
3. Verify backup integrity from existing artifacts.
4. Perform restore tests only under separate operational authorization.
5. Coordinate a future BUTTER receipt for backup evidence. The kiosk still must not receive credentials or remote execution authority.

Do not treat the Samsung SSD, ZFS RAIDZ, QNAP RAID, or `@Recently-Snapshot` as restore proof.
