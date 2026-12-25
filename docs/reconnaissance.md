# GH-OPS-001 reconnaissance

This report records the monitoring architecture observed before operational-intelligence work. Private addresses, credentials and infrastructure-specific labels are omitted.

## Current console

The production console is a native systemd service. The API is read-only and caches Prometheus snapshots. Existing views present scrape state, host gauges, storage inventory, containers, Home Assistant counts, security coverage and local findings. Measurements are shown with limited interpretation, persistence or recovery guidance.

Release numbering on `main` is 0.5.4. The next feature release is 0.6.0.

## Live collection

Prometheus retention is 15 days. Query concurrency and timeout are sufficient for batched console queries. Twelve configured scrape targets were up during reconnaissance: node exporters, cAdvisor, Home Assistant, Prometheus, SNMP exporter and the NAS SNMP job.

Prometheus currently has no loaded recording or alerting rule groups. The repository contains optional host-protection alert examples, but those rules are not active in the live Prometheus process.

`/api/status` cached responses completed in a few milliseconds after the first refresh. Intelligence evaluation must reuse the existing snapshot and must not issue one Prometheus query per rule or resource.

## Metric capability summary

| Family | Source | Semantics | Operational use |
| --- | --- | --- | --- |
| `up`, scrape duration/samples | Prometheus | Target availability and scrape cost | Availability and monitoring health |
| `node_cpu_*`, `node_load*` | Node exporter | Utilization and load | Compute contention when combined with CPU count |
| `node_memory_MemAvailable_bytes` | Node exporter | Available memory | Memory pressure; free memory alone is insufficient |
| `node_filesystem_*` | Node exporter | Mount capacity and read-only state | Host capacity and filesystem health |
| `node_hwmon_temp_celsius` | Node exporter | Sensor temperature | Thermal advisory |
| `node_network_*_errs_total` | Node exporter | Interface error counters | Reliability, using increase over a window |
| `node_nf_conntrack_*` | Node exporter | Connection tracking occupancy | Network/service pressure |
| `node_timex_sync_status` | Node exporter | Clock synchronization | Security/maintenance |
| `node_textfile_scrape_error` | Node exporter | Textfile collector read errors | Monitoring coverage |
| `node_vmstat_oom_kill` | Node exporter | OOM events | Reliability |
| `gamehendge_kiosk_*` ZFS/SMART | Textfile collectors | Pool, member and disk health | Storage intelligence |
| `gamehendge_*_success_seconds` | Collectors | Completion timestamps | Collector freshness, distinct from scrape freshness |
| `gamehendge_qnap_volume_*` | SNMP exporter | User volume capacity and status | NAS capacity and reported state |
| QNAP pool/RAID/disk series | SNMP exporter | Vendor health tables | Absent on the live appliance |
| HOST-RESOURCES storage | SNMP exporter | Filesystem measurements | Capacity cross-check; system mounts stay separate |
| `container_*` | cAdvisor | Container CPU, memory, health | Host-level container pressure; restart counts are incomplete |
| `homeassistant_entity_available` | Home Assistant | Entity availability | IoT coverage and unavailable devices |
| `smartmon_*` | Optional SMART exporter | Device SMART attributes | Names exist; no current healthy-device series were returned |
| SSH, backup and restore evidence | Optional textfile collectors | Auth and protection evidence | Not present in live Prometheus |
| Inference/Hailo metrics | AI host | Service telemetry | Host metrics only; inference remains unmonitored |

## Historical coverage

Host filesystem series with host labels covered about 22 hours during reconnaissance. NAS vendor volume series covered about 3 hours. Collector error counters covered about 3 hours. Capacity forecasts must refuse a countdown when the observation window is too short.

## Live operational conditions observed

These conditions are examples of evidence the engine must interpret. They are not a complete incident list.

- A NAS user volume is above 90% used and reports a warning state. Absolute free space remains large, so urgency depends on both percentage and remaining bytes.
- NAS SNMP is reachable, but pool, RAID and disk tables are absent. Coverage is incomplete. RAID health is unknown.
- A storage host ZFS pool is online. One member has historical checksum and CRC counters. Those counters are not, by themselves, an active disk failure.
- Dedicated ZFS and SMART collectors are fresh. An older combined storage writer timestamp is stale. Hardware must not be marked failed from that writer alone.
- One monitor host root filesystem is above 80% used.
- Home Assistant reports unavailable entities.
- Backup, restore and SSH evidence metrics are missing, which is a coverage gap rather than proof of overdue backups or an authentication incident.

## Design constraints

- Keep the React, TypeScript, Python, Prometheus and systemd architecture.
- Persist incidents outside the replaceable application directory.
- Do not execute remediation from the kiosk.
- Do not invent RAID membership or service dependencies from similar names.
- Do not treat missing telemetry as zero, and do not resolve incidents because a collector disappeared.
