# BUTTER adapter and contract review

Pull request 8 remains open on `feat/butter-gatus-adapters` at `ba79e8f`. The same adapter commit was applied to `feat/praesidium-1228` for candidate review. Live ingestion stays disabled.

## Contracts

| Schema | Role |
| --- | --- |
| `butter.observation.v1` | Producer receipt from the separate BUTTER repository |
| `gamehendge.inventory.receipt.v1` | Kiosk consumer receipt |
| `gamehendge.gatus.v1` | Independent monitor observation, fixture-only |

The kiosk remains an observation consumer. It does not receive SSH credentials, execute BUTTER errands, invoke unrestricted remote commands, or remediate infrastructure.

## Review findings

- Malformed, incompatible, unverified, stale, and unauthorized receipts are rejected.
- Replayed `receiptId` values are rejected in the 0.7.1 candidate.
- Fixture receipts remain labeled and are not treated as live observations.
- Unsupported and conflicting observations are retained as such.
- BUTTER documentation prefers operator-mediated file transfer for the first handoff.
- Production 0.7.0 does not ingest live BUTTER receipts.

## Merge recommendation

Do not merge pull request 8 into production commissioning, and do not enable live ingestion, until both the BUTTER producer and the kiosk consumer have passed their respective trust and operational acceptance requirements.

The adapter is suitable for continued fixture review on the candidate branch.
