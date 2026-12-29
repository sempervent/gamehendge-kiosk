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

## BUTTER observation mapping

BUTTER publishes `butter.observation.v1`. The kiosk consumes `gamehendge.inventory.receipt.v1`.

| BUTTER field | Kiosk field |
| --- | --- |
| `schema_version` | Must be `butter.observation.v1` |
| `stable_host_identity` | `resourceId` and `hostId` when identity is observed |
| `observed_host` | `hostId` |
| `capability_id` | `capability` |
| `capability_version` | `capabilityVersion` |
| `utc_observation_timestamp` | `observedAt` |
| `verification_status` | `verificationStatus`; only `passed` is accepted. Unsigned `passed` is not authenticated provenance. |
| `data_provenance` | `provenance` |
| `unsupported_observations` | `unsupportedFields` |
| `conflicting_evidence` | `conflictingObservations` |
| `execution_host` | Provenance detail |
| `observation_freshness` | Producer stamp. The kiosk recomputes current versus stale from the observation timestamp and capability windows: identity/inventory 7200 s, health/time 1800 s. The 60 s producer window remains receipt verification, not the display current policy. |
| `cpu_count` / `logical_cpu_count` | Installed logical CPU capacity. Not live utilization. |
| `mem_total_kib` | Installed memory capacity. Not live demand. |
| `authorization_outcome` | Reject unauthorized observations |

Malformed, incompatible, unverified, stale, unauthorized or replayed receipts are rejected. The kiosk does not execute BUTTER, does not receive SSH credentials, and does not treat receipts as a replacement for Prometheus telemetry. Live receipt ingestion remains disabled until the transfer mechanism and trust model are explicitly approved.

`butter.envelope.v1` authentication belongs to the collector outside the kiosk. Live `butter.observation.v1` and `butter.receipt.v1` documents are rejected unless they are labeled fixtures or carry collector provenance from a verification boundary outside the kiosk. Unsigned `verification_status=passed` is not authenticated provenance. The kiosk does not hold an HMAC signing key. Preview publication must remain collector-verified. Production ingestion remains disabled.

## Related interfaces

- Gatus observations use `gamehendge.gatus.v1`. Until Gatus is commissioned, the interface stays empty or fixture-only.
- Maintenance intent uses `gamehendge.maintenance.v1` and is recorded with `ops_maint_record.py` or private policy. The kiosk remains read-only.
- Fleet operating state uses `gamehendge.fleet.v1` and separates desired state from observed availability and monitoring state.
