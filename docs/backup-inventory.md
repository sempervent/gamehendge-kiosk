# Backup and recovery evidence inventory

Read-only inventory. No backup job was executed and no sensitive data was transferred.

Distinguish these facts separately:

- Backup exists
- Backup completed successfully
- Backup integrity verified
- Restore demonstrated
- Recovery objective known
- Backup destination independent

Redundancy, snapshots, synchronization, RAID, and a migrated copy are not a demonstrated recoverable backup.

| Asset | Exists | Completed | Integrity | Restore | Recovery objective | Independent destination | Coverage |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Heimdall migration pilot | no | no | no | no | no | no | missing |
| Bertha Compose and application configuration | no | no | no | no | no | no | missing |
| OleSteamy production console state | no | no | no | no | no | no | missing |
| Private BUTTER operational configuration | no | no | no | no | no | no | missing |
| McGrupp storage | no | no | no | no | no | no | missing |
| Tela critical data | no | no | no | no | no | no | missing |
| OleSteamy kiosk configuration | no | no | no | no | no | no | missing |
| Bertha application data | no | no | no | no | no | no | missing |
| Bertha Docker named volumes | no | no | no | no | no | no | missing |
| Prometheus configuration and data | no | no | no | no | no | no | missing |
| Home Assistant | no | no | no | no | no | no | missing |
| Pi-hole configuration | no | no | no | no | no | no | missing |

Home Assistant backup sensors are present. `sensor.backup_backup_manager_state` is available. Last successful backup, last attempt, next schedule, and backup size sensors are unavailable. Unavailable sensors are not a completed backup.

The 0.7.1 upgrade created `/opt/gamehendge-console.upgrade-backup.MUI8vqTZ`. That directory is an application rollback copy on the same host. It is not an independent backup and its contents were not readable without operator sudo.

Do not treat the Samsung SSD, ZFS RAIDZ, QNAP RAID, or `@Recently-Snapshot` as restore proof.
