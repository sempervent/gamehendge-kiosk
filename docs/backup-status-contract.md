# Backup status contract

BUTTER `backup.status` is the first next capability proposal. It is not implemented or enabled.

The kiosk contract is `gamehendge.backup.status.contract.v1`. It prepares classification for later authenticated receipts. It does not create backup jobs, execute restores, or run the Heimdall migration.

## Distinctions

Keep these facts separate:

- Backup exists
- Backup completed successfully
- Backup integrity verified
- Restore demonstrated
- Recovery objective known
- Backup destination independent

Redundancy, snapshots, synchronization, RAID, and a migrated copy are not a demonstrated recoverable backup. A checksum is not a restore test.

## Required receipt fields

Authenticated `backup.status` evidence must carry resource identity, host identity, observation time, capability and version, receipt identifier, verification status, provenance, configured state, last attempt, last success, last integrity check, last restore test, destination independence, and recovery objective.

Missing evidence remains `evidence-unavailable`. The kiosk does not execute backups.

## Current coverage

McGrupp pool ONLINE, historical device warnings, absent known data corruption, historical scrub evidence, and missing backup/restore evidence remain separate. Backup evidence is currently missing for the inventoried assets.
