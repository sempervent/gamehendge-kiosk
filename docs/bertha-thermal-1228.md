# Bertha thermal comparison, 28 December 2026

Read-only investigation. No stress tests were run. A reboot is not evidence that cooling maintenance is complete.

## Boot and current observation

- Boot time: 2026-12-27 10:14:14 America/New_York
- Uptime at 17:55: 1 day 7 hours
- Package sensor: `platform_coretemp_0` `Package id 0`
- Prometheus package temperature at 17:56: 49 C, later samples 73 C. The sensor swings quickly.
- SSH sysfs package reading at 17:55: 73 C; cores 68 C and 74 C
- Load average: about 1.05 to 1.69 on 4 CPUs
- CPU utilization: ordinary workload, roughly 3% to 27% depending on the sample window
- Memory: 31 GiB total, about 26 GiB available
- Swap: 976 MiB total, about 922 MiB used
- Fan telemetry: absent. Missing fan RPM is not proof of fan failure.
- Package throttle duration coverage: lifetime counters exist; interval duration is not collected as a rate series
- Console thermal summary: 6 hour peak 100 C, 89 minutes at or above 80 C

## Comparable windows

Lifetime throttle counts must not be compared across boots. The previous boot accumulated a large lifetime counter. The current boot counter reset.

| Window | Samples | Min C | Max C | Avg C | Share of samples ≥ 80 C |
| --- | ---: | ---: | ---: | ---: | ---: |
| 24 hours before reboot | 1407 | 47 | 100 | 66.3 | 31.3% |
| Current boot after first 5 minutes | 1897 | 45 | 100 | 65.5 | 30.6% |
| Last 6 hours | 361 | 46 | 100 | 63.2 | 24.1% |
| Last 1 hour | 61 | 47 | 94 | 60.0 | 19.7% |

Package throttle counter deltas:

- 24 hours before reboot: +1,582,375
- First 6 hours after reboot: +7,465
- Current boot through 17:54: +1,402,993
- Last 6 hours: +29,130
- Last 1 hour: +38

The last hour is quieter than the preceding hours. Peaks of 100 C remain present after the reboot.

## Conclusion

The available evidence does **not** support a cooling improvement. Temperature distribution and 100 C peaks are similar to the pre-reboot window. Recent throttle rate is lower than the pre-reboot day, but that is not enough to declare the thermal problem resolved.

Status: **insufficient evidence of improvement; residual thermal risk remains**.

Operator confirmation is still required for:

- Actual maintenance performed
- Approximate start and completion
- Current service availability
- Whether the maintenance blackout is retired

The recorded maintenance entry `maint:bertha:1227` remains `unknown`.
