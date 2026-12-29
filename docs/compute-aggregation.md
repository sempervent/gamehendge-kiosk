# Fleet compute aggregation

Gamehendge Overview reports capacity-weighted fleet CPU and memory. Host percentages are never averaged.

## Inventory

Participating Linux compute hosts are the configured `node-exporter` targets, reconciled with host roles, Prometheus observations, and verified BUTTER inventory receipts. Tela remains a NAS appliance. QNAP/SNMP CPU and memory semantics are unsupported for these gauges. Forbin is a storage role without a Linux exporter in the current target inventory. Hailo and other accelerators are separate capability categories.

Errand Wolfe, Wilson, and Reba are outside the current console target inventory. They are not enrolled by this aggregation.

The console does not create a competing authoritative inventory. Observed Prometheus CPU and memory counts are not installed inventory.

## CPU definition

Observation window: 2 minutes.

Primary utilization:

```
busy logical CPU equivalents = sum((1 - idle_rate) * logical_cpus)
observed logical CPUs        = sum(logical_cpus) over eligible hosts
fleet CPU utilization        = 100 * busy / observed
```

`logical_cpus` is the count of current `node_cpu_seconds_total{mode="idle"}` series. This is logical CPU capacity, not a physical-core count and not a benchmark-normalized throughput measure.

Non-idle time is the existing host CPU definition (`100 * (1 - idle)`). I/O wait and steal are included in occupied capacity and are also reported separately. Active execution is non-idle minus I/O wait minus steal when those modes are present. Guest time is already included in user/nice and is not added again.

Eligible hosts must be participating, monitored, fresh, and free of duplicate exporter labels. Stale, offline, intentionally offline, and Prometheus-unavailable hosts are excluded from the live denominator. Their capacity is reported as unobserved or unknown rather than as zero demand.

If no eligible CPU observations exist, the gauge shows `UNKNOWN`, not `0%`.

Fleet headroom does not clear an individual host thermal, CPU, storage, or memory constraint. Compute reports those host constraints separately from the capacity-weighted gauges.

## Memory definition

```
estimated used = MemTotal - MemAvailable
fleet memory   = 100 * sum(used) / sum(MemTotal)
```

A host contributes only when MemTotal and MemAvailable are both fresh and available does not exceed total. Swap is reported separately and is not physical RAM. Container working set is not added again.

Installed inventory memory, observed usable memory, estimated used memory, estimated available memory, swap occupancy, paging, and unavailable capacity remain distinct. Verified BUTTER `cpu_count` / `logical_cpu_count` and `mem_total_kib` are installed capacity. They do not replace Prometheus utilization and they do not invent demand for an unobserved host.

## Coverage

`COMPLETE` means every commissioned participating Linux `node-exporter` host has fresh observations. That is complete observed-cohort coverage. It is not complete physical Gamehendge inventory coverage.

The console keeps these capacity layers separate:

- Installed capacity from authenticated inventory receipts
- Commissioned console hosts
- Monitored Linux exporters
- Currently observed eligible capacity

Each gauge reports calculation time, 2-minute window, source, eligible/expected hosts, observed capacity, known inventory capacity where receipts exist, missing capacity, exclusions, and `COMPLETE` / `PARTIAL` / `UNKNOWN`.

Partial coverage is labeled `PARTIAL`. Displayed percentages use reduced precision when coverage is incomplete.

## Worked fixtures

CPU: 4×20% + 4×10% + 4×40% + 1×80% = 3.6 busy / 13 logical CPUs = 27.692...%, not the arithmetic mean 37.5%.

Memory: 8 GiB used of 32 GiB plus 3 GiB used of 4 GiB = 11 / 36 GiB = 30.555...%, not the average of 25% and 75%.
