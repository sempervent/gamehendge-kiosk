# Operational intelligence

Release 0.7.0 keeps operational findings tied to live telemetry. Dashboard timestamps use America/New_York while stored incident times remain UTC. Clock offset, timezone inventory and monitoring-path outages are evaluated separately from host failure. Thermal incidents include package throttle duration when that optional collector is present. Duration is not treated as lost throughput. The console still reads Prometheus. It interprets those measurements as explicit rule evaluations, persistent incidents, evidence and recommended operator actions.

The engine does not execute remediation. It does not call an external model. Missing telemetry stays unknown.

## Architecture

1. The existing snapshot collects targets, host stats and storage inventory.
2. `ops.py` evaluates rules against that snapshot.
3. Findings become incidents with stable identities `{ruleId}:{resourceId}`.
4. Incident state is stored in SQLite outside the replaceable application directory.
5. `/api/status` includes an `operations` object. Dedicated endpoints expose the same evaluation.

Evaluation failure leaves the existing monitoring views available. The Operations view then reports that intelligence evaluation failed.

## Concepts

| Term | Meaning |
| --- | --- |
| Measurement | A Prometheus or collector value |
| Finding | A rule result for one resource |
| Incident | A finding that requires attention, with lifecycle |
| Recommendation | A justified operator action |
| Recovery | Fresh evidence that the recovery condition is met |

## Resource model

Resources are built from configured scrape targets and observed storage rows. Supported types include host, target, pool, dataset, volume, filesystem, disk, appliance and collector.

Parent links use observed pool membership when the collector reports it. RAID membership and service dependencies are not inferred from similar names.

Private policy may list `expectedOffline` hosts. Those hosts produce an informational expected-offline finding instead of an urgent outage.

## Rule evaluation

Each rule has a stable identifier, required measurements, severity, confidence, evidence, recovery text and a runbook reference.

States: Normal, Pending, Active, Recovering, Resolved, Unknown, Not applicable, Suppressed.

Every applicable rule/resource evaluation returns Normal, Violating, Indeterminate, Stale, Not applicable or Evaluation error. Absence of a finding is neither recovery nor telemetry loss. Fresh normal evidence moves an incident to Recovering and then Resolved after recovery persistence. Missing or stale evidence preserves the unresolved incident as Unknown. A single normal sample does not resolve a sustained condition unless the rule explicitly allows immediate recovery. Recovering and Resolved incidents drop any earlier Unknown reason.

Queue totals count unique unresolved incidents. Primary categories are Act now, Investigate, Schedule maintenance and Improve monitoring. Active, Recovering and Unknown are state counts. A recovering incident is not counted as a second queue item.

Severity:

- P1: critical failure or immediate material risk
- P2: significant degradation or urgent action
- P3: investigation or developing issue
- P4: advisory or coverage gap
- Informational: context without a required action

Confidence describes evidence strength: Confirmed, High, Moderate, Low, Unknown. A confirmed counter does not confirm a cause.

## Incident persistence

Native systemd uses `StateDirectory=gamehendge-console`, which maps to `/var/lib/gamehendge-console`. Compose uses the `console-state` volume. Override with `INCIDENT_DB` if needed.

Schema version 1 stores incident payloads and a bounded event log. Resolved incidents and events older than `retentionDays` are removed. The Prometheus time-series database is not copied.

Acknowledgement mutations are not exposed. The API remains read-only. Operator completion is recorded with `ops_complete.py` into a private state file.

## Capacity and forecasting

Capacity rules use both utilization and available bytes. Default thresholds are advisory 75%, warning 85%, urgent 90% and critical 95%. Recovery is severity-aware: advisory 72%, warning 82%, urgent 87% and critical 92%. An urgent finding that falls into the warning range de-escalates without changing incident identity. Resource-specific overrides are allowed in private policy.

Overlapping ZFS datasets, pool mounts and QNAP representations are not summed. Root filesystems and dedicated pool or volume rows are evaluated independently. Private policy may confirm relationships such as a remote mount representing a logical volume. A confirmed duplicate keeps one primary capacity action and retains supporting measurements. Raw pool allocation and usable remote-mount capacity stay distinct.

Forecasts use Prometheus range queries and a linear trend. A countdown is withheld when samples or the observation window are insufficient, or when the trend is flat, decreasing or unstable. Extrapolation is an estimate, not a guarantee.

A large absolute change is not classified as flat merely because the percentage of a large volume is small. Forecasts report both the window change and the relative daily fraction. Exhaustion forecasts remain withheld unless the trend is increasing, the fit is adequate, and the observation window is long enough.

QNAP vendor history may still be in 1024-byte units. Trend direction remains usable. Displayed capacity uses the normalized snapshot bytes.

## Storage, monitoring and coverage

- An ONLINE pool with a stable historical checksum or CRC counter is operational maintenance evidence. ONLINE is not complete health, and stable historical counters are not an active disk failure.
- An increasing checksum counter is a separate reliability finding.
- CRC errors are treated as transport evidence.
- A reachable exporter with a stale collector timestamp is a monitoring finding, not a hardware failure.
- Successful QNAP SNMP collection without RAID or disk tables is a coverage gap. RAID health stays unknown.
- A down NAS target is a monitoring-path incident. Last-known volume values are not treated as current capacity, and a failed scrape does not by itself prove the appliance is unavailable. The volume, vendor-state and RAID-coverage evaluations remain as stale or unknown rather than disappearing from the evaluation set.
- Missing restore verification evidence uses a distinct runbook from an overdue restore test.
- Every actionable finding carries a why field that states the operational consequence.

## Runbooks

`runbooks/library.json` contains the initial read-only library. Commands interpolate only identifiers that match a strict safe pattern. The kiosk displays commands and does not execute them.

## Operator policy

Copy `ops-policy.example.json` to a private `ops-policy.json` or set `OPS_POLICY`. Do not commit the private file. Invalid or contradictory thresholds are rejected at evaluation time.

Configurable fields include retention, capacity thresholds, collector freshness, SMART and compute thresholds, expected-offline hosts, criticality and disabled rules.

## API

Existing `/api/status` remains compatible and now includes `operations`.

Additional read-only endpoints:

- `GET /api/operations`
- `GET /api/incidents`
- `GET /api/incidents/{id}`
- `GET /api/resources`
- `GET /api/findings`
- `GET /api/forecast`
- `GET /api/coverage`
- `GET /api/events`
- `GET /api/runbooks`
- `GET /api/runbooks/{id}`

Keep the API on loopback. Responses can contain internal resource labels.

## Operator guide

1. Start on Operations. Read the assessment, then the highest-priority queue.
2. Open Actions for the full queue. Filter by severity or queue.
3. Open an incident. Read evidence, uncertainty, next action and recovery criteria.
4. Use Storage, Hosts, Scrapes and the other technical views to inspect the underlying measurements.
5. Run only the recommended read-only checks. The console will not change the infrastructure.
6. Recovery requires fresh measurements that meet the stated recovery condition. A collector returning is not enough if the original condition is still present.

If Operations reports normal observed operation, still review coverage gaps. Unknown is not healthy.

## Persistence backup and rollback

Back up `/var/lib/gamehendge-console/incidents.sqlite` or the Compose volume before an upgrade if incident history must be retained independently of the application backup.

`manage.sh upgrade` replaces application files and the unit. It does not delete the systemd state directory. Rolling back application code leaves schema version 1 in place. If a future schema is incompatible, restore the SQLite file from backup after stopping the console.

## Known limitations

- No Prometheus recording or alerting rules are required. Live Prometheus currently has none loaded.
- Acknowledgement and notifications are not implemented. A maintenance window is evaluated only when private policy supplies both start and end.
- Timezone inventory requires the optional timezone collector. Missing timezone metrics remain unverified.
- Container restart counts are not assumed from cAdvisor.
- DNS, backup, restore and SSH evidence rules activate only when those measurements exist. Missing evidence is a coverage finding.
- Inference service metrics are not collected.
- Forecasts need several hours of history. Current queryable Prometheus history supports about one day, so 7-day and 30-day exhaustion forecasts remain withheld.
- Correlation currently suppresses child storage evaluation when the host exporter is down. It does not invent a full dependency graph.
- The engine is a vertical slice plus the rules supported by current measurements. It is not a complete CMDB.
