# Maintenance register

Maintenance intent comes from explicit operator evidence. Failed scrapes are not planned maintenance.

The kiosk is read-only. It does not shut down, restart, or otherwise change infrastructure.

## Record a private maintenance entry

From an operator shell, without adding a kiosk mutation API:

```
python3 ops_maint_record.py bertha planned --reason "Cooling inspection" --expected-start 1798380000 --expected-completion 1798387200 --dependency prometheus
```

The default register is `~/.local/state/gamehendge-console/maintenance.json`, mode 0600. Production systemd uses `ProtectHome=yes`, so a later production deployment should place the same JSON in private policy `maintenanceRegister` or in a systemd credential named `maintenance.json`. Do not make the register world-readable.

Times are stored as UTC unix seconds. The dashboard displays America/New_York.

## States

- planned
- active
- recovery-verification
- completed
- expired
- abandoned
- unknown

Each record can carry the target, operator reason, expected and actual start and completion, affected dependencies, pre-maintenance observations, post-maintenance observations, recovery verification status, and an operator note.

Physical work can be operator-confirmed while recovery verification remains open. Do not invent maintenance timestamps that the operator did not report. Service recovery is not thermal remediation.

Synthetic preview records are labeled `SYNTHETIC` and are not actual completed maintenance.
