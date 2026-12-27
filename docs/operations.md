# Operations and security coverage

## Deploy and verify

From an existing native clone, run git pull --ff-only, then sudo bash manage.sh upgrade. This preserves your current launcher and reads the private .env in the checkout. Reload Chromium. The legacy /healthz console field stays at 0.1.0 for older startup scripts. Use /api/status for the application release. Release 0.7.0 also exposes /api/operations. Operator-facing timestamps use America/New_York. Internal timestamps remain UTC. Incident history is stored in the systemd state directory and is preserved across application upgrades.

Optional private policy belongs in ops-policy.json or OPS_POLICY. Copy ops-policy.example.json and keep the private file out of git. The native service uses DynamicUser and loads the policy through systemd credentials, so `manage.sh` installs the private file mode 600. `.env` remains mode 600 because systemd reads it before dropping privileges.

    curl -fsS http://127.0.0.1:8787/api/status | python3 -c '
    import json,sys
    d=json.load(sys.stdin)
    print(d["release"],d["errors"],d["zfsSource"])
    for t in d["targets"]:
        if t["job"]=="node-exporter":
            print(t["host"],t["state"],sorted(d["stats"].get(t["host"],{})))
    print("Storage",d["stats"].get("storage",{}))'

Check the header shortcuts Ops, Actions, Storage, Hosts and Queue, wrap the navigation in both directions, and scroll long alert lists. The Queue count is the unique unresolved incident total, not a severity overlay. At 1280 × 400 check Operations, Actions and the last row of each host view. Confirm that a down target identifies the failed monitoring path and that missing RAID tables remain a coverage gap. Validate a few values against Prometheus and the host. If the backend is unavailable, the last snapshot remains visible with an explicit offline or stale banner and recover on reconnect. The header shows the age of the local snapshot. The Services page shows individual scrape age. Keep clocks synchronized. See [operational intelligence](intelligence.md) for incident investigation and recovery.

## Interpret before acting

Security counts five fields for each configured Linux node. The numerator counts reported values even when concerning. Missing values remain unknown. The panel is a triage tool. It cannot establish that a host is uncompromised.

|Signal|Meaning and next check|
|---|---|
|APT|Sum of apt_upgrades_pending across reported series. Check source labels for overlapping counts and verify package-list freshness locally. General update backlog includes non-security updates.|
|Reboot|node_reboot_required. If missing, check whether the installed collector only emits positive results.|
|Clock|node_timex_sync_status. Check time synchronization before comparing hosts or interpreting log timelines.|
|Textfile|node_textfile_scrape_error. A zero means no reported read/parse error. It cannot identify an obsolete but valid file.|
|SSH|Matching failed and accepted messages in a rolling 15-minute window. Five failed messages warrant review. Compare with normal activity and successful sessions locally. Never sum overlapping windows.|
|Resilience|Review read-only root, less than 10% root space, failed services, OOM kills and network errors over one hour, and conntrack at or above 85%. Counter increases are estimates. Investigate before attributing a problem to abuse.|
|Recovery|Check successful job age and verified restore age separately. Defaults assume backup within 36 hours and verified restore within 90 days. Missing evidence remains incomplete. Use your own recovery requirements.|

No host-specific identifiers are needed in source control. Keep the API on loopback. The local display can reveal internal labels. Keep it in a trusted physical location.

## Optional SSH collection

Pilot on one systemd host running Node Exporter. Review monitoring/install.sh, monitoring/textfile_dir.py and evidence.py first. Use a trusted copy of the repository. Run on the monitored host, independently of the kiosk service. The installer uses an explicit `--collector.textfile.directory` when present, otherwise the Node Exporter default `/var/lib/prometheus/node-exporter`. Copying `evidence.py` alone does not install the timer.

    sudo bash monitoring/install.sh
    systemctl list-timers gamehendge-auth.timer
    sudo journalctl -u gamehendge-auth.service -n 12 --no-pager

The installer discovers the exporter directory, installs the helper and a two-minute systemd timer, and performs an initial run. It does not modify the exporter, SSH service or firewall. The service reads the system journal as root and writes only aggregate counts and a timestamp. It requires an active SSH unit or socket and at least 15 minutes of uptime and journal history. A young journal can cause the initial command to exit unsuccessfully. The timer remains installed. Investigate unexpected errors before expanding deployment.

The collector matches standard English OpenSSH Failed/Accepted messages from sshd, sshd-session and sshd-auth. Confirm the journal actually receives those messages on this OS by comparing an ordinary known successful SSH session with the next sample. No log messages, users or client addresses are exported. Rotation, forwarding, filtering and nonstandard authentication can make these counts incomplete. They do not cover application, VPN or NAS logins. A sample older than five minutes is hidden.

Verify in Prometheus after a scrape:

    gamehendge_ssh_failures_15m
    gamehendge_ssh_accepted_15m
    time() - gamehendge_auth_last_success_seconds

To retire the timer, run sudo bash monitoring/install.sh remove. The helper and files are retained for backup jobs. Remove gamehendge_auth.prom from the confirmed exporter directory if retiring this feed permanently.

## Recovery evidence

Use sudo bash monitoring/install.sh hooks on a host needing only the helper. The installer prints the actual exporter directory. Pass that directory as an absolute path in the job environment. The helper records an event when invoked. It performs no backups and checks no data itself.

Only append the following to a job's success branch after its backup has completed and been validated:

    /usr/local/lib/gamehendge/evidence.py backup "$TEXTFILE_DIR"

Only after restoring data into an isolated destination and verifying usable content, run:

    /usr/local/lib/gamehendge/evidence.py restore "$TEXTFILE_DIR"

Never schedule the evidence commands unconditionally. Use one host-level completion per operation after all required datasets pass. Record the tested dataset, recovery time, integrity check and operator in the backup log. Keep independent off-host evidence because a compromised machine can modify its local textfiles.

## Optional Prometheus evaluation

Copy monitoring/rules.yml to the monitoring server, review the thresholds and check it with the installed promtool before applying. Use a filename outside the watched rules glob while staging. Confirm the active rule_files glob first. Back up any existing file before replacement. Validate the entire Prometheus configuration and reload only after both checks succeed. Verify the new group in /rules and check the configured notification receiver with a planned test. To roll back, restore the previous rules, validate and reload again.

Rules cover SSH bursts, stale SSH evidence, textfile errors, read-only root, and overdue recovery evidence. Series that have never existed or disappeared entirely require an explicit expected-source inventory for absent-series alerts. The console exposes gaps even without those rules. Prometheus alerts may overlap local checks. Counts are findings, not incident counts. Test off-host notification delivery independently of the kiosk.

## Storage ownership

Inspect the actual exporter directory and storage timer. Compare both embedded time values against time() in Prometheus. Do not use scrape time as proof of collection. If one combined file owns both ZFS and SMART, set ZFS_TIMESTAMP_SOURCE=combined in the private .env before upgrading. If a separate ZFS job owns pool data choose dedicated. Auto prefers the dedicated timestamp when present. A truly stale source must be repaired at the writer. The console suppresses storage values after 15 minutes. Dataset availability and raw pool free space can differ.

## Optional thermal throttle duration

Node Exporter reports throttle event counts. Kernel duration counters are collected only by the optional helper. Review `monitoring/thermal_throttle.py` and `monitoring/install_thermal.sh` first. The helper reads sysfs, publishes package counters once, and does not clear kernel counters. Duration is time spent throttled, not lost computational throughput.

    sudo bash monitoring/install_thermal.sh
    systemctl list-timers gamehendge-thermal.timer

The host exporter must already expose a textfile directory. A containerized exporter with no textfile mount cannot ingest these metrics until that directory exists.

Verify:

    gamehendge_cpu_package_throttle_seconds_total
    gamehendge_cpu_package_throttle_max_seconds
    time() - gamehendge_cpu_throttle_collected_seconds

To retire the timer, run `sudo bash monitoring/install_thermal.sh remove`.

## Optional timezone inventory

Node Exporter does not report the system timezone. Review `monitoring/timezone.py` and `monitoring/install_timezone.sh` first. The helper records whether the host timezone is `America/New_York`. A UTC clock can still be synchronized. Do not install the collector without authorization.

    sudo bash monitoring/install_timezone.sh
    systemctl list-timers gamehendge-timezone.timer

Verify:

    gamehendge_timezone_policy_match
    time() - gamehendge_timezone_collected_seconds

To retire the timer, run `sudo bash monitoring/install_timezone.sh remove`.

## Optional inference collection

Install only on the AI host after reviewing `monitoring/inference.py` and `monitoring/install_inference.sh`. The collector probes `/api/tags` and `/api/version` with a short timeout. It records HTTP reachability and model inventory separately. It does not run a generation benchmark and it does not treat HTTP success as accelerator health.

    sudo bash monitoring/install_inference.sh
    systemctl list-timers gamehendge-inference.timer

Verify:

    gamehendge_inference_up
    gamehendge_inference_inventory_up
    gamehendge_inference_models
    gamehendge_inference_accelerator_established
    time() - gamehendge_inference_collected_seconds

`gamehendge_inference_accelerator_established` remains 0 until a separate approved probe establishes accelerator health. HTTP success is not accelerator failure. To retire the timer, run `sudo bash monitoring/install_inference.sh remove`.

## Further coverage

Prioritize a separate monitoring heartbeat and alert-delivery test. Next add supported security-update classification and source age per OS, administrative changes and remote access events from the gateway and identity providers, then TLS expiry and external availability for owned services. Collect explicit successful and failed backup jobs and per-dataset restore results. Keep raw logs in an access-controlled logging system and send low-cardinality aggregates to Prometheus. Review collector coverage after each new host and test restore and alert delivery on a recurring schedule. Remove retired hosts, collectors, rules and private inventory entries together.

## Storage inventory in 0.4.0

Open Storage, select a host on the left, then tap a row. Scroll each pane independently. The overview covers all inventory hosts. Fault indicates a negative measurement such as a degraded pool. Check includes low space (at most 10% free), read errors, stale writers and unreachable targets. Limited indicates missing coverage. Capacity only means the NAS reported space without a RAID health signal. Healthy applies to the checks received. A mounted filesystem alone cannot establish disk health.

The status API exposes individual records in `stores`. The old `stats.storage` entry now contains writer clocks only. Filesystem names, dataset names and mount paths are visible to kiosk users. Avoid posting the entire payload publicly. The inventory covers supported mounted filesystems reported by configured node exporters, the storage role's custom metrics, and configured QNAP targets. Entries may represent several layers of one disk. Do not add their sizes. Unmounted shares and devices without exporter metrics cannot be enumerated.

### Optional native ZFS inventory

On the ZFS host, copy both monitoring/install_zfs.sh and monitoring/zfs_inventory.py to the same private directory. Run:

```bash
sudo python3 -I zfs_inventory.py
sudo bash install_zfs.sh
sudo systemctl status gamehendge-kiosk-zfs.timer --no-pager
```

The installer reads the running node exporter textfile directory. For a container or a nonstandard service, supply its existing host-side textfile directory as argument one. Confirm the path maps to the exporter. The ZFS service reads zpool and zfs every two minutes, publishes a separate file and never changes the pool. It records pool health, raw capacity, dataset used and available bytes, RAID topology, member identity and ZFS error counters. A companion SMART timer reads member disks every five minutes with `smartctl -H -A` and never starts a self-test. Both helpers need Python 3.7 or later, systemd and local ZFS utilities. SMART collection also needs `smartctl`. Collection failure leaves the previous inventory file in place and writes an explicit failure metric, so stale values are not marked fresh. A fresh dedicated inventory takes precedence for the matching pool, dataset, member or disk. Combined-writer timestamps remain attached to combined-writer metrics.

To remove the helpers, disable the timers with `sudo systemctl disable --now gamehendge-kiosk-zfs.timer gamehendge-kiosk-smart.timer`, stop the matching services, remove only `gamehendge_kiosk_zfs.prom`, `gamehendge_kiosk_zfs_status.prom`, `gamehendge_kiosk_smart.prom` and `gamehendge_kiosk_smart_status.prom` from that directory, the four unit files in `/etc/systemd/system` and `/usr/local/libexec/gamehendge-kiosk-zfs` plus `/usr/local/libexec/gamehendge-kiosk-smart`. Then run `sudo systemctl daemon-reload`. Combined storage writers are left unchanged.

### Optional SNMP storage table

On the Linux Docker host install python3-yaml. Find the exporter with `docker ps --format '{{.Names}} {{.Image}}'`. Use the module, auth profile name and target from the existing Prometheus scrape. This helper expects the default /etc/snmp_exporter/snmp.yml bind mount and a single plain YAML configuration.

```bash
sudo python3 -I snmp_storage.py --container "$container" --module "$module" --auth "$profile" --target "$target"
```

It tests the running image with a temporary loopback listener on an automatically selected free port. It requests a free port from the kernel and retries a startup collision without stopping any other container. It uses the existing credential file locally. Inspect the returned descriptions. If the expected data volumes are present, repeat with --apply. This rewrites YAML formatting and comments, saves a private backup beside the file, and restarts the exporter. If configuration is generated, update its source of truth too. Check scrape duration against the Prometheus timeout and confirm the target stays up. To roll back, copy the printed backup over the original host file and restart that exporter. No change to Prometheus routing is required.

A successful uptime scrape does not establish that the NAS supports HOST-RESOURCES-MIB. Version 0.5.4 probes each resource category independently: QTS 5 volume, pool, RAID and disk tables under 1.3.6.1.4.1.55062.1.10; NAS-MIB Storage Manager volume, pool, RAID and disk tables under 1.3.6.1.4.1.24681.1.4; the extended system volume table (1.3.6.1.4.1.24681.1.3.17); the legacy system volume table (1.3.6.1.4.1.24681.1.2.17); HOST-RESOURCES-MIB; and identity objects including sysDescr plus QTS model and firmware when those OIDs respond. Each candidate uses the existing auth profile and is tested in a temporary exporter. Successful sources are merged. If no layout succeeds, the running configuration stays intact. The legacy table reports capacity strings rather than bytes. The kiosk preserves those values verbatim and omits the percentage gauge for that layout. HOST-RESOURCES rows that are kernel, firmware or service mounts are classified as system filesystems and kept behind a separate control. User data volumes, pools and RAID groups are not double-counted, and their capacities are not summed. Published QNAP MIBs do not expose pool-to-RAID or RAID-to-disk identifier lists, so those resources stay unlinked unless a future appliance MIB provides the identifiers. QNAP volume status is displayed as reported, except that a truncated Warning value is normalized to WARNING. Published QNAP MIBs describe volume capacity in bytes. When a live appliance reports 1024-byte units that match the HOST-RESOURCES user volume, the console converts those vendor sizes to bytes before display. RAID and disk health appear only when those tables return values. Capacity pressure, operational health and telemetry freshness stay independent.

To obtain the appliance MIB, sign in to QTS as an administrator, open Control Panel, then Network and File Services, then SNMP, and download NAS.mib. Compare the downloaded objects with the helper tables before applying a configuration. Do not disable SNMPv3 authentication or privacy.

After applying, wait two scrape intervals and fetch /api/status. Inspect all targets whose job is qnap, and all stores with job qnap. An empty errors list only confirms that Prometheus returned successful query responses. It does not guarantee storage samples exist. If the helper reports complete volumes but the API remains empty, check the Prometheus qnap job for gamehendge_qnap_volume_size_bytes, gamehendge_qnap_volume_size_text or hrStorageSize and verify its host label matches the private inventory.
