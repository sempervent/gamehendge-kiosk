# Bertha thermal and memory comparison, 28 December 2026

Read-only investigation. No stress tests, governor changes, power-limit changes, application restarts, or service placement changes were executed. A reboot is not evidence that cooling maintenance is complete.

## Distinctions

- Historical thermal risk: last-six-hour package temperature reached 98 C, and earlier boot history reached 100 C.
- Current risk: package temperature was 48-50 C at the latest observation, with last-hour maximum 92 C.
- Physical maintenance completion: `maint:bertha:1227` remains `unknown`. Operator confirmation has not been received.
- Demonstrated effectiveness: not established. Current 50 C is not recovery from historical excursions above 90 C.

These windows are successive observations, not a controlled before-and-after experiment.

## Current observation

- Boot time: 2026-12-27 10:14:14 America/New_York
- Observation time: 2026-12-28 18:42 America/New_York
- Package sensor: `platform_coretemp_0` `temp1` 48 C; earlier Prometheus sample 50 C
- Console host temperature uses the maximum hwmon reading and is not the same series as package `temp1`
- Load average: 1.12 on 4 CPUs
- CPU utilization last hour: average 19.9%, maximum 24.9%
- Memory: 31.2 GiB total, about 26.6 GiB available
- Swap: 977 MiB total, about 902 MiB used
- Current swap-in rate: near zero. Current swap-out rate: 0
- Fan telemetry: absent
- Package throttle count: 1,403,119
- Last-hour package throttle increase: +38
- Last-six-hour package throttle increase: +3,296
- Package throttle duration sysfs: `package_throttle_total_time_ms` 11,010,624. Prometheus duration series remain absent.

## Comparable windows

| Window | Samples | Min C | Max C | Avg C | Share of samples ≥ 80 C |
| --- | ---: | ---: | ---: | ---: | ---: |
| Last 6 hours | 361 | 46 | 98 | 60.9 | 20.5% |
| Last 1 hour | 61 | 47 | 92 | 57.8 | 18.0% |

The previous last-hour maximum was 94 C and the previous last-six-hour maximum was 96 C. The new six-hour maximum is higher because the window moved, not because a controlled experiment was run.

## Findings

- Residual thermal risk remains. Peaks above 90 C continue after the reboot.
- High temperature occurs during modest CPU load.
- Package throttling continues.
- Fan and throttle-duration coverage remain absent from Prometheus.
- Swap occupancy remains high. Current paging is quiet. Available RAM is still about 27 GiB.

## Operator procedure for package throttle-duration instrumentation

This procedure is justified because duration is present in sysfs and absent from Prometheus. Do not install it under the current directive.

1. Confirm the textfile directory used by node-exporter on Bertha.
2. Copy `monitoring/thermal_throttle.py`, `monitoring/textfile_dir.py`, and `monitoring/install_thermal.sh` to Bertha through an authorized operator path.
3. Run `sudo bash monitoring/install_thermal.sh` only after separate authorization.
4. Confirm `gamehendge_cpu_package_throttle_seconds_total` appears in Prometheus.
5. Do not clear kernel counters. Duration is time spent throttled, not lost throughput.

Do not run stress tests or modify Bertha services from this finding.

## Maintenance status

`maint:bertha:1227` remains `unknown`. Thermal remediation is not declared successful.
