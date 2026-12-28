# Bertha thermal and memory comparison, 28 December 2026

Read-only investigation. No stress tests, governor changes, power-limit changes, application restarts, or service placement changes were executed. A reboot is not evidence that cooling maintenance is complete.

## Boot and current observation

- Boot time: 2026-12-27 10:14:14 America/New_York
- Observation time: 2026-12-28 18:27 America/New_York
- Package sensor: `platform_coretemp_0` `Package id 0`
- Current package temperature: 50 C sysfs, 54 C Prometheus sample
- Load average: 2.10, 1.66, 1.35 on 4 CPUs
- CPU utilization last hour: average 19.8%, maximum 24.9%
- Memory: 31.2 GiB total, 26.6 GiB available
- Swap: 977 MiB total, 922 MiB used
- Current swap-in rate: 0.03 pages/s. Current swap-out rate: 0
- Fan telemetry: absent. Missing fan RPM is not proof of fan failure.
- Package throttle duration: sysfs `package_throttle_total_time_ms` is present on cpu0 as 11,010,624 ms. Prometheus duration series are absent.

## Comparable windows

Lifetime throttle counts must not be compared across boots. Core throttle counters are per-core and are not independent package events. CPU0 and CPU2 share core 0. CPU1 and CPU3 share core 1.

| Window | Samples | Min C | Max C | Avg C | Share of samples ≥ 80 C |
| --- | ---: | ---: | ---: | ---: | ---: |
| Last 6 hours | 360 | 46 | 96 | 61.0 | 20.6% |
| Last 1 hour | 61 | 47 | 94 | 55.9 | 14.8% |

Package throttle counter deltas:

- Current boot package count: 1,403,119
- Last 6 hours: +3,325
- Last 1 hour: +38

The earlier last-six-hour increase of 29,130 is stale relative to this window.

## Correlation

Last-hour CPU utilization stayed near 20% while package temperature still reached 94 C. That is high temperature during otherwise modest load.

The 6-hour CPU average was 27.5% with a maximum of 55.9%. Temperature peaks remain present after those busier samples.

Current top container CPU consumers include `cosmic-architect-backend-1`, `cosmic-architect-game-db-1`, `plex-plex-1`, and `cadvisor`. Prometheus itself is a small consumer: about 1.4% of one CPU and 390 MiB RSS.

Swap occupancy over the last 6 hours averaged 84% and reached 100%. Swap-out averaged 10 pages/s and peaked at 457 pages/s. Current paging is near zero while occupancy remains high. High swap occupancy without current paging is not the same fact as active memory pressure, but the earlier paging burst is real.

## Findings

- Residual thermal risk remains. Peaks above 90 C continue after the reboot.
- High temperature occurs during modest CPU load.
- Package throttling continues at a lower recent rate than the earlier six-hour report.
- Fan and throttle-duration coverage remain absent from Prometheus.
- Swap is nearly full. Current paging is quiet. Available RAM is still about 27 GiB.

## Operator inspection

1. Confirm whether physical cooling work was actually performed, and record start and completion only from operator evidence.
2. Inspect chassis airflow and whether a CPU fan is present and spinning. Do not change fan controls from this finding.
3. Compare current package temperature with load before changing service placement.
4. Review swap consumers if occupancy remains near full after the next observation window.
5. Do not treat current 50 C as recovery from the historical 100 C excursions.

## Smallest throttle-duration proposal

The optional collector already exists as `monitoring/thermal_throttle.py` and `monitoring/install_thermal.sh`. After separate authorization, install that timer on Bertha so Prometheus can collect `gamehendge_cpu_package_throttle_seconds_total`. Do not clear kernel counters. Duration is not measured performance loss.

## Maintenance status

`maint:bertha:1227` remains `unknown`. Operator confirmation of physical maintenance, timestamps, and thermal remediation effectiveness has not been received. Thermal remediation is not declared successful.
