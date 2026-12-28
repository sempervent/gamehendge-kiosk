# Cybersecurity and resilience coverage

Gamehendge is not secure merely because no security events are collected. Missing telemetry is a coverage gap, not a clean bill of health. No security score is computed from absent signals.

| Signal | Actual source | Collection | Operational value | False-positive risk | Privacy | Overhead | Cadence | Current coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SSH authentication failures | Node textfile / journal match where installed | Optional host collector | Detects burst failures | Shared NAT, scanners, expired keys | Counts only; no identities exported | Low | 15 min window | Partial: 1 of 6 expected hosts |
| Successful privileged logins | Not collected as a dedicated authorized feed | None | Confirms unexpected admin access | Automation sessions | High if usernames are exported | Low | 15 min | Missing |
| SSH host identity conflicts | Operator inventory notes | Manual / BUTTER later | Detects cloned host keys | Reinstall without inventory update | Host keys are sensitive | Low | On enrollment | Incomplete; Reba remains a separate action |
| Account inventory and privilege review | Not collected | None | Finds unexpected sudoers | Service accounts | High | Low | Weekly | Missing |
| Pending OS security updates | `apt_upgrades_pending` where reported | Node exporter textfile | Patch backlog | Non-security updates counted together | Low | Low | Hours | Partial |
| Reboot requirements | `node_reboot_required` where reported | Node exporter | Kernel/userspace restart need | Collector emits only positive results | Low | Low | Hours | Partial |
| TLS certificate expiration | Not collected | None | Prevents silent expiry | Internal names | Low | Low | Daily | Missing |
| DNS health | Pi-hole node metrics only | Node exporter | Host up, not resolver correctness | Local `/etc/hosts` answers | Query logs are sensitive | Low | Minutes | Host only |
| Unexpected service exposure | Not scanned | None | Finds unintended listeners | Lab services | Medium | Medium | Daily | Missing; no network-wide discovery authorized |
| Container health and image provenance | cAdvisor plus Docker inspect on demand | cAdvisor | Runtime presence, not supply-chain proof | Recreated containers | Image names | Medium | 15 s scrape | Runtime only |
| Backup age | Home Assistant backup sensors and host backup timestamps | HA scrape / textfile | Recovery readiness | Sensor rename | Low | Low | Hours | Evidence unavailable on expected hosts |
| Restore verification age | Restore timestamps where present | Textfile | Proves recoverability | Checksums without restore | Low | Low | Weekly | Missing |
| Time synchronization | `node_timex_sync_status` and offsets | Node exporter | Timeline integrity | Scrape delay vs clock drift | Low | Low | 15 s | Present; timezone inventory unverified |
| Filesystem capacity | Node filesystem metrics, QNAP, ZFS | Existing collectors | Exhaustion risk | Shared dataset space | Low | Low | 15 s | Present for known stores |
| Storage redundancy | ZFS topology and QNAP RAID tables | Dedicated collectors | Surviving disk loss | Unknown RAID is not healthy RAID | Low | Low | Minutes | ZFS present; Tela RAID unknown |
| Monitoring blind spots | Target inventory vs expected roles | Console | Separates outage from missing collector | Over-alerting on optional jobs | Low | Low | Each evaluation | Explicit coverage queue |
| Single points of failure | Role map: Prometheus on Bertha, NAS, ZFS | Inventory | Shows correlated outage domains | Overstating independence | Low | Low | Review | Documented; Gatus not commissioned |

Security findings and monitoring coverage gaps stay separate. No vulnerability scans, credential attempts, or remediation changes are authorized by this matrix.
