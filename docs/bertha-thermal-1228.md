# Bertha thermal and memory comparison, 28 December 2026

Read-only investigation. No stress tests, governor changes, power-limit changes, application restarts, or service placement changes were executed. A reboot is not evidence that cooling maintenance is complete. The thermal-duration collector remains a proposal and is not installed.

## Distinctions

- Physical maintenance: completed. The operator confirmed cooling maintenance and thermal paste reapplication. Exact maintenance timestamps and unreported procedures are not recorded.
- Service recovery: observed. Bertha services and monitoring recovered after the earlier reboot. Recovery of services is not thermal remediation.
- Thermal remediation effectiveness: not established. Current package temperature is a later observation, not a controlled before-and-after result.
- Residual thermal risk: present. Historical peaks above 90 C, continuing throttle evidence, and the operator suspicion that Bertha may inherently run hot remain open.
- Operator suspicion: Bertha may inherently run hot. That suspicion is not a measured thermal rating.

These windows are successive observations, not a controlled experiment.

## Maintenance register

`maint:bertha:1227` is `recovery-verification`. Physical work is operator-confirmed. Recovery verification of thermal effectiveness is still required. `actualStart` and `actualCompletion` remain unset because the operator did not report timestamps.

## Current observation

Later live preview samples continued to show Bertha package temperature in the 50-70 C range, last-hour throttle increases, and a six-hour peak near 99 C. Fan telemetry and Prometheus throttle-duration series remain absent. Package throttle duration remains present in sysfs.

High temperature has occurred during modest CPU load in earlier windows. Later samples also showed elevated CPU on Bertha while fleet CPU remained low. Aggregate fleet headroom does not clear this host constraint.

## Findings

- Residual thermal risk remains after operator-confirmed physical maintenance.
- Service recovery is not evidence that cooling work reduced thermal excursions.
- Fan and throttle-duration coverage remain absent from Prometheus.
- Swap occupancy on Bertha remains a separate memory constraint.

## Operator procedure for package throttle-duration instrumentation

This procedure is justified because duration is present in sysfs and absent from Prometheus. Do not install it under the current directive.

1. Confirm the textfile directory used by node-exporter on Bertha.
2. Copy `monitoring/thermal_throttle.py`, `monitoring/textfile_dir.py`, and `monitoring/install_thermal.sh` to Bertha through an authorized operator path.
3. Run `sudo bash monitoring/install_thermal.sh` only after separate authorization.
4. Confirm `gamehendge_cpu_package_throttle_seconds_total` appears in Prometheus.
5. Do not clear kernel counters. Duration is time spent throttled, not lost throughput.

Do not run stress tests or modify Bertha services from this finding.

## Maintenance status

Physical maintenance is completed. Thermal remediation is not declared successful.
