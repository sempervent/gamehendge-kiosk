# Inventory and capability receipt contract

Schema: `gamehendge.inventory.receipt.v1`

The kiosk consumes discrete verified observations. It does not execute errands, enroll hosts, or create a competing hardware inventory.

BUTTER provides discrete verified receipts. Prometheus provides time-series telemetry. Gatus, when commissioned, will provide independent active availability checks.

Until authoritative receipts exist, the console may load synthetic fixtures. Fixture evidence is labeled and is not live infrastructure data.

## Receipt fields

| Field | Meaning |
| --- | --- |
| `resourceId` | Stable resource identity |
| `hostId` | Host identity |
| `hardwareModel` | Reported hardware model, or unknown |
| `architecture` | Reported architecture, or unknown |
| `intendedRole` | Operator or inventory role |
| `observedAvailability` | Discrete availability observation |
| `observedAt` | Observation timestamp, UTC unix seconds |
| `capability` | Capability name |
| `capabilityVersion` | Capability version |
| `receiptId` | Receipt identifier |
| `verificationStatus` | Verification status |
| `provenance` | Evidence source |
| `unsupportedFields` | Fields the producer could not supply |
| `conflictingObservations` | Conflicting receipts for the same identity |

Unsupported extra fields are retained as unsupported rather than silently becoming inventory.

Conflicting observations for the same resource and capability are reported. The kiosk does not pick a winner.

## Related interfaces

- Gatus observations use `gamehendge.gatus.v1`. Until Gatus is commissioned, the interface stays empty or fixture-only.
- Maintenance intent uses `gamehendge.maintenance.v1` and is recorded with `ops_maint_record.py` or private policy. The kiosk remains read-only.
- Fleet operating state uses `gamehendge.fleet.v1` and separates desired state from observed availability and monitoring state.
