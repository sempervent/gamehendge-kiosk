# Release 0.7.1

This candidate corrects rack presentation and operational reliability after production acceptance of 0.7.0. It is not a commissioned Gatus or BUTTER deployment.

## What changed

- Incident detail answers what happened, where, why it matters, how it is known, what to do, and how to verify recovery.
- Findings carry an operational classification so missing coverage is not presented as a host failure.
- Storage opens on a known-store overview. Physical pool or volume capacity is not added to dataset, share or bind-mount views of the same data.
- Scrapes fit the 1280 × 400 rack display without a secondary findings banner.
- Gatus interpretation distinguishes host reachability from Prometheus readiness. Fixtures remain labeled and uncommissioned.
- Inventory receipts reject replayed receipt identifiers. Live BUTTER ingestion stays disabled.
- Storage overview lists every known store on the 1280 × 400 rack display and formats used capacity separately from utilization.

## Production

Do not upgrade production from this candidate without a separate authorization. Production remains 0.7.0 until that authorization exists.

Preview stays on `127.0.0.1:8788` with a separate incident database.
