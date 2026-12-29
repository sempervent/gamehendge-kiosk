# Production incident register

Supplemental 1228D evidence does not rewrite production history. Production remains 0.7.1. Preview now records Bertha physical maintenance as recovery-verification, keeps McGrupp historical ZFS/CRC evidence open, and keeps Tela WARNING and capacity findings open. ONLINE is not complete health. See [SUMMA operations](summa-1228.md), [McGrupp storage](mcgrupp-1228.md), and [Tela inspection](tela-1228.md).

Observed from production 0.7.0 at 2026-12-28 18:28 America/New_York. Unique unresolved incidents: 22. Action partition: 2 act now, 2 investigate, 6 maintenance, 12 coverage. Severity overlay: P1 0, P2 2. State: 21 active, 1 recovering. Related disk incidents `GH.ZFS.ERROR.HIST` and `GH.SMART.CRC` remain in the register and are held out of the unique queue while `GH.DISK.MAINT` is the primary. Production incident history was not modified.

## DEGRADED PERFORMANCE

### GH.QNAP.STATE:volume:tela:tela

- Severity: P2 · State: Active · Queue: Act now
- What happened: tela reported WARNING
- Where: tela · volume:tela:tela
- Why it matters: A vendor WARNING can hide an independent appliance condition and must be inspected with current evidence.
- How we know: Vendor volume state WARNING
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the appliance volume state and capacity evidence. The vendor warning cause is not present in SNMP.
- How to verify: Appliance reports a non-warning volume state.
- Authorization required: no
- Diagnose: Review utilization, available bytes and collector age in Storage.; Identify large datasets or shares before changing retention.

### GH.HOST.TEMP:host:bertha

- Severity: P3 · State: Recovering · Queue: Investigate
- What happened: bertha CPU temperature 50.0 C
- Where: bertha · host:bertha
- Why it matters: Sustained CPU temperature above operator policy can cause throttling or instability.
- How we know: CPU cpu-package Package id 0 on platform_coretemp_0 is 50.0 C
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-28 18:18:42 / 2026-12-28 18:28:21
- What to do: Inspect current workload and classified CPU sensors before changing cooling.
- How to verify: CPU temperature remains below 75 C.
- Authorization required: yes
- Diagnose: ssh bertha-ops 'cat /sys/class/hwmon/hwmon*/temp*_input'; ssh bertha-ops 'grep -H . /sys/devices/system/cpu/cpu0/thermal_throttle/*'; Identify the CPU package and core sensors from hwmon labels on bertha.; Compare current CPU utilization, load, I/O wait and throttle counters.; Inspect cooling and airflow. Verify fans only where RPM is reported.; Do not change fan controls, CPU frequency or stop services from this finding.

## CAPACITY RISK

### GH.CAP.VOLUME:volume:tela:tela

- Severity: P2 · State: Active · Queue: Act now
- What happened: tela capacity pressure
- Where: tela · volume:tela:tela
- Why it matters: Capacity pressure can stop writes even when the device still reports online.
- How we know: Used 91.3% of 125194072244224 bytes. Free space fell by 59.7 GiB over 78 hours.
- Confidence / freshness: Confirmed / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the largest consumers and retention policy. Do not dismiss the free-space loss because the percentage of the large volume is small.
- How to verify: Utilization falls below 87% with fresh measurements.
- Authorization required: yes
- Diagnose: Review Tela volume utilization and vendor WARNING separately from RAID health.; Review utilization, available bytes and collector age in Storage.; Identify large datasets or shares before changing retention.

### GH.CAP.POOL:pool:mcgrupp:icculus

- Severity: P4 · State: Active · Queue: Schedule maintenance
- What happened: icculus capacity pressure
- Where: mcgrupp · pool:mcgrupp:icculus
- Why it matters: Capacity pressure can stop writes even when the device still reports online.
- How we know: Used 79.6% of 39857296506880 bytes
- Confidence / freshness: Confirmed / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the largest consumers and retention policy.
- How to verify: Utilization falls below 72% with fresh measurements.
- Authorization required: no
- Diagnose: Review utilization, available bytes and collector age in Storage.; Identify large datasets or shares before changing retention.

### GH.CAP.FS:filesystem:bertha:/

- Severity: P4 · State: Active · Queue: Schedule maintenance
- What happened: bertha / capacity pressure
- Where: bertha · filesystem:bertha:/
- Why it matters: Capacity pressure can stop writes even when the device still reports online.
- How we know: Used 82.4% of 249365385216 bytes
- Confidence / freshness: Confirmed / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the largest consumers and retention policy.
- How to verify: Utilization falls below 72% with fresh measurements.
- Authorization required: no
- Diagnose: ssh bertha-ops 'df -hT /'; Review utilization, available bytes and collector age in Storage.; Identify large datasets or shares before changing retention.

### GH.CAP.FS:filesystem:bertha:/mnt/icculus

- Severity: P4 · State: Active · Queue: Schedule maintenance
- What happened: bertha /mnt/icculus capacity pressure
- Where: bertha · filesystem:bertha:/mnt/icculus
- Why it matters: Capacity pressure can stop writes even when the device still reports online.
- How we know: Used 82.1% of 28053161115648 bytes
- Confidence / freshness: Confirmed / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the largest consumers and retention policy.
- How to verify: Utilization falls below 72% with fresh measurements.
- Authorization required: no
- Diagnose: ssh bertha-ops 'df -hT /mnt/icculus'; Review utilization, available bytes and collector age in Storage.; Identify large datasets or shares before changing retention.

## KNOWN MAINTENANCE

### GH.SMART.AGE:pool:mcgrupp:icculus

- Severity: P4 · State: Active · Queue: Schedule maintenance
- What happened: icculus aging disk maintenance
- Where: mcgrupp · pool:mcgrupp:icculus
- Why it matters: Aging disks increase maintenance planning need without proving current failure.
- How we know: 4 disks exceed the operator age policy of 50000 hours
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Plan staged replacement using age, redundancy and backup readiness.
- How to verify: Replacement planning is recorded; health remains independently evaluated.
- Authorization required: no
- Diagnose: ssh mcgrupp-ops true  # zpool is collector-owned; do not start a scrub from the kiosk; Review individual power-on hours, SMART health and pool redundancy.; Confirm backup and restore readiness before planning replacement.

## MISSING COVERAGE

### GH.IOT.BACKUP:service:multibeast:backup

- Severity: P3 · State: Active · Queue: Investigate
- What happened: Home Assistant backup evidence unavailable
- Where: multibeast · service:multibeast:backup
- Why it matters: Without backup evidence, recovery readiness for Home Assistant cannot be confirmed.
- How we know: Unavailable backup sensors: sensor.backup_next_scheduled_automatic_backup, sensor.backup_last_successful_automatic_backup, sensor.backup_last_attempted_automatic_backup, sensor.backup_last_successful_automatic_backup_size
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the Home Assistant backup integration and confirm whether backups are configured.
- How to verify: Backup evidence sensors become available or the operator records that automatic backups are not configured.
- Authorization required: no
- Diagnose: Confirm the Home Assistant scrape is up.; Inspect the backup manager entity and backup integration status.; Record last update times for each unavailable backup sensor.; Do not treat unavailable backup sensors as a confirmed backup failure.

### GH.SEC.SSH.COVERAGE:coverage:ssh

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: SSH authentication telemetry: 1 of 6 expected hosts covered
- Where: olesteamy, bertha, multibeast, pi-ai, pi-hole, mcgrupp · coverage:ssh
- Why it matters: Missing SSH telemetry is a coverage gap, not an authentication burst.
- How we know: Expected hosts: olesteamy, bertha, multibeast, pi-ai, pi-hole, mcgrupp
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Install or repair the SSH evidence collector on each uncovered host.
- How to verify: Valid SSH collector measurements become available on every expected host.
- Authorization required: no
- Diagnose: List expected, covered and uncovered hosts from the incident evidence.; On each uncovered host, check whether the SSH evidence collector metrics exist.

### GH.BKP.EVIDENCE:coverage:backup

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: Backup evidence: 0 of 6 expected hosts covered
- Where: olesteamy, bertha, multibeast, pi-ai, pi-hole, mcgrupp · coverage:backup
- Why it matters: Missing backup evidence means recovery readiness cannot be confirmed.
- How we know: Expected hosts: olesteamy, bertha, multibeast, pi-ai, pi-hole, mcgrupp
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Install or repair the backup evidence collector on each uncovered host.
- How to verify: Valid backup timestamps become available on every expected host.
- Authorization required: no
- Diagnose: List uncovered hosts from the incident evidence.; Check whether backup and restore collector metrics exist on each host.

### GH.BKP.RESTORE.MISSING:coverage:restore

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: Restore verification evidence: 0 of 6 expected hosts covered
- Where: olesteamy, bertha, multibeast, pi-ai, pi-hole, mcgrupp · coverage:restore
- Why it matters: Missing restore verification evidence means restore readiness cannot be confirmed.
- How we know: Uncovered hosts: olesteamy, bertha, multibeast, pi-ai, pi-hole, mcgrupp
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Install or repair restore-verification evidence on each uncovered host.
- How to verify: Valid restore verification timestamps become available.
- Authorization required: no
- Diagnose: List uncovered hosts from the incident evidence.; Check whether restore-verification metrics exist on each host.

### GH.QNAP.COVERAGE:appliance:tela

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: tela RAID and disk telemetry unavailable
- Where: tela · appliance:tela
- Why it matters: Missing RAID and disk tables leave appliance health unknown.
- How we know: SNMP scrape is up
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Inspect the appliance MIB and SNMP helper output.
- How to verify: Pool, RAID and disk tables return measurements.
- Authorization required: no
- Diagnose: A successful SNMP scrape is not RAID or disk health.; Compare the appliance MIB with the SNMP helper tables.; Do not disable SNMPv3.

### GH.MON.WRITER:collector:mcgrupp:storage-writer

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: mcgrupp legacy storage writer ready for retirement review
- Where: mcgrupp · collector:mcgrupp:storage-writer
- Why it matters: A stale legacy writer is a coverage and cleanup question, not proof that storage telemetry is lost.
- How we know: Legacy writer age 348606s
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Verify replacement coverage, document rollback, and retire the legacy writer only after operator review.
- How to verify: Replacement collectors remain fresh.
- Authorization required: no
- Diagnose: curl -fsS http://172.16.1.78:9090/-/ready; Identify the legacy service, timer and output files.; Identify overlapping metric families.; Verify replacement ZFS and SMART collector coverage and freshness.; Document rollback before any retirement.

### GH.AI.COVERAGE:service:pi-ai:inference

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: pi-ai inference telemetry unavailable
- Where: pi-ai · service:pi-ai:inference
- Why it matters: Without inference telemetry, service health and model availability stay unknown.
- How we know: Only host metrics are collected for the AI role.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Add inference service metrics if that coverage is required.
- How to verify: Inference service metrics are collected.
- Authorization required: no
- Diagnose: Compare expected collectors with live metric families.

## UNVERIFIED STATE

### GH.HOST.TIMEZONE:host:olesteamy

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: olesteamy timezone unverified
- Where: olesteamy · host:olesteamy
- Why it matters: This condition can hide a real fault or leave recovery unverified.
- How we know: Timezone inventory is not currently collected.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-26 19:41:11 / 2026-12-28 18:28:21
- What to do: Use the platform timezone mechanism. Do not hardcode a fixed offset.
- How to verify: Fresh timezone inventory reports America/New_York.
- Authorization required: no
- Diagnose: Read the host timezone identifier.; Distinguish timezone configuration from clock synchronization.

### GH.HOST.TIMEZONE:host:bertha

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: bertha timezone unverified
- Where: bertha · host:bertha
- Why it matters: This condition can hide a real fault or leave recovery unverified.
- How we know: Timezone inventory is not currently collected.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-26 19:41:11 / 2026-12-28 18:28:21
- What to do: Use the platform timezone mechanism. Do not hardcode a fixed offset.
- How to verify: Fresh timezone inventory reports America/New_York.
- Authorization required: no
- Diagnose: Read the host timezone identifier.; Distinguish timezone configuration from clock synchronization.

### GH.HOST.TIMEZONE:host:multibeast

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: multibeast timezone unverified
- Where: multibeast · host:multibeast
- Why it matters: This condition can hide a real fault or leave recovery unverified.
- How we know: Timezone inventory is not currently collected.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-26 19:41:11 / 2026-12-28 18:28:21
- What to do: Use the platform timezone mechanism. Do not hardcode a fixed offset.
- How to verify: Fresh timezone inventory reports America/New_York.
- Authorization required: no
- Diagnose: Read the host timezone identifier.; Distinguish timezone configuration from clock synchronization.

### GH.HOST.TIMEZONE:host:pi-ai

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: pi-ai timezone unverified
- Where: pi-ai · host:pi-ai
- Why it matters: This condition can hide a real fault or leave recovery unverified.
- How we know: Timezone inventory is not currently collected.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-26 19:41:11 / 2026-12-28 18:28:21
- What to do: Use the platform timezone mechanism. Do not hardcode a fixed offset.
- How to verify: Fresh timezone inventory reports America/New_York.
- Authorization required: no
- Diagnose: Read the host timezone identifier.; Distinguish timezone configuration from clock synchronization.

### GH.HOST.TIMEZONE:host:pi-hole

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: pi-hole timezone unverified
- Where: pi-hole · host:pi-hole
- Why it matters: This condition can hide a real fault or leave recovery unverified.
- How we know: Timezone inventory is not currently collected.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-26 19:41:11 / 2026-12-28 18:28:21
- What to do: Use the platform timezone mechanism. Do not hardcode a fixed offset.
- How to verify: Fresh timezone inventory reports America/New_York.
- Authorization required: no
- Diagnose: Read the host timezone identifier.; Distinguish timezone configuration from clock synchronization.

### GH.HOST.TIMEZONE:host:mcgrupp

- Severity: P4 · State: Active · Queue: Improve monitoring
- What happened: mcgrupp timezone unverified
- Where: mcgrupp · host:mcgrupp
- Why it matters: This condition can hide a real fault or leave recovery unverified.
- How we know: Timezone inventory is not currently collected.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-26 19:41:11 / 2026-12-28 18:28:21
- What to do: Use the platform timezone mechanism. Do not hardcode a fixed offset.
- How to verify: Fresh timezone inventory reports America/New_York.
- Authorization required: no
- Diagnose: Read the host timezone identifier.; Distinguish timezone configuration from clock synchronization.

## HISTORICAL EVENT

### GH.DISK.MAINT:disk:mcgrupp:wwn-0x5000cca267db2e14

- Severity: P3 · State: Active · Queue: Schedule maintenance
- What happened: wwn-0x5000cca267db2e14 related checksum and CRC evidence
- Where: mcgrupp · disk:mcgrupp:wwn-0x5000cca267db2e14
- Why it matters: Related checksum and CRC counters on one disk need inspection without assuming causation.
- How we know: ZFS checksum counter 8
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Verify backup readiness, inspect both trends, and identify the physical disk. Checksum 8 and CRC 143 were unchanged over the last 24 hours and 7 days.
- How to verify: Operator records the inspection and confirms both counters remain stable.
- Authorization required: no
- Diagnose: ssh mcgrupp-ops true  # zpool is collector-owned; do not start a scrub from the kiosk; smartctl -A /dev/disk/by-id/wwn-0x5000cca267db2e14; zpool status -v icculus; Compare current counters with historical samples.

### GH.HOST.TEMP.HIST:host:bertha

- Severity: P4 · State: Active · Queue: Schedule maintenance
- What happened: bertha historical CPU thermal excursions
- Where: bertha · host:bertha
- Why it matters: Repeated excursions can indicate cooling or workload issues even after temperature recovers.
- How we know: Six-hour package peak remains 100 C. Current package temperature is 50 C.
- Confidence / freshness: High / fresh
- First / last observed: 2026-12-25 16:42:16 / 2026-12-28 18:28:21
- What to do: Review cooling, workload and throttle history during a maintenance window.
- How to verify: Operator records the thermal review. Current temperature recovery is evaluated separately.
- Authorization required: no
- Diagnose: ssh bertha-ops 'cat /sys/class/hwmon/hwmon*/temp*_input'; ssh bertha-ops 'grep -H . /sys/devices/system/cpu/cpu0/thermal_throttle/*'; Identify the CPU package and core sensors from hwmon labels on bertha.; Compare current CPU utilization, load, I/O wait and throttle counters.; Inspect cooling and airflow. Verify fans only where RPM is reported.; Do not change fan controls, CPU frequency or stop services from this finding.

