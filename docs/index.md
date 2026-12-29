# Gamehendge Console

A self-hosted, touch-friendly infrastructure monitoring console. React and TypeScript frontend, read-only Prometheus queries and a Python backend. Supports native systemd or Docker Compose deployment.

## Configure

Clone this repository and copy .env.example to .env. Edit it locally:

    cp .env.example .env
    chmod 600 .env
    vim .env

PROMETHEUS_URL is the trusted Prometheus HTTP endpoint. HOST_ROLES is a JSON object mapping logical roles to Prometheus host labels. TARGET_INVENTORY is a JSON array of objects with host, job and interval (seconds). The example uses synthetic labels. Set the variables to match your own targets. Do not commit .env. The inventory.yaml file is a synthetic fallback for tests and development.

## Validate before deployment

Run `bash manage.sh preflight` from the checkout. It reads the private .env, rejects example hosts and URLs, queries Prometheus and checks the configured host/job pairs. It does not modify the service. Staging and upgrading repeat the check automatically. Partial availability is allowed so a degraded host can still be monitored. If the installed service was restored after a failed upgrade, correct the checkout configuration before retrying.

## Deploy

The production frontend is included. To operate the API independently use Docker Compose with the local configuration:

    docker compose up -d --build
    curl -fsS http://127.0.0.1:8787/healthz

The API binds only to loopback and reads Prometheus. Use an SSH tunnel to preview from another machine. Do not expose the unauthenticated API on untrusted networks.

For a Linux Openbox kiosk, manage.sh supports an optional staged systemd or Compose deployment. Review the generic example paths in the script and adapt them to your own installation. It preserves a backup of the kiosk launcher, replaces the local HTML URL with the console HTTP URL, and can roll back. It requires root, Python 3, curl and systemd. Save local graphical work before restarting a display manager.

    sudo bash manage.sh stage
    sudo bash manage.sh status
    sudo bash manage.sh activate

Restart the graphical session after activation. For Compose as a managed kiosk deployment, use the docker subcommand instead of stage. Choose one method. For an existing native managed installation, pull the latest code and use the in-place upgrade command. It validates the local configuration, backs up the installed application and unit, restarts only the console service, and restores the previous version if verification fails. It leaves the existing launcher unchanged.

    git pull --ff-only
    sudo bash manage.sh upgrade

Reload the browser after a successful upgrade if it already opens the HTTP console. There is no need to rerun activation or restart the display manager. For an existing Compose deployment use its own rollback command before staging.

    sudo bash manage.sh rollback

Restart the graphical session after rollback if the launcher had been activated. The old local page and any independent collector remain intact.

## Telemetry

The console shows targets, CPU, memory, load, network rates, storage, containers, home automation, AI host metrics, power sensors and alerts. Availability is assessed by scrape status and age. The storage view also checks embedded collector completion timestamps. Missing series remain unknown. SNMP uptime is agent uptime, and does not establish array or disk health. Container image-series counts and aggregated network rates are approximations. Power sensors are individual reported values, not an aggregate rack total. No external notifications are sent.

Storage freshness follows the producer of each record. Pool, dataset and member rows from the dedicated ZFS inventory use that writer's timestamp. Disk SMART rows use the SMART writer timestamp when those metrics exist. A newer unrelated timestamp is not applied to another collector's measurements. Missing values stay unknown.

## Development

    npm install
    npm test
    npm run build

For backend tests:

    uv run --with-requirements requirements-dev.txt python -m pytest test_console.py test_ops.py test_stores.py test_preflight.py

With the service running on loopback, install Playwright Chromium and run:

    npx playwright test kiosk.spec.ts

Build documentation with uvx mkdocs build --strict. Rebuild and commit dist when frontend source changes. Frontend installs use the committed `package-lock.json` and `npm ci`.

## Release 0.2.0

Security, Resilience and Recovery add host-level reporting, collector age checks, optional SSH aggregates and explicit backup/restore evidence. See [operations and verification](operations.md) before enabling any optional host collectors or Prometheus rules. The existing native deployment can use the upgrade command. A display update alone installs no monitoring agents.

## Release 0.2.1

Security, Resilience and Recovery show only hosts and columns with current readings. The counts show how much of the inventory is reporting. A dash marks an individual missing sample. Zero is a measurement. Recovery uses the security query group. A failed query, stale collector or overdue report remains visible. Storage now dedicates the third panel to SMART disk health.

## Release 0.3.0

Tap **All views** to jump to any of 16 screens. The overview shows one segment per scrape target. Tap it for Services, or tap the findings bar for Alerts.

- **Hosts** shows a single Linux host and its latest resource readings.
- **Scrapes** prioritizes unhealthy targets, then slow scrapes. Age is time since the last scrape. Cycle is the configured interval.
- **Trends** shows up to ten minutes of browser session history. Reloading clears it. CPU and memory are arithmetic means across hosts reporting each metric. Traffic sums monitored host interfaces and can include both ends of a transfer. It does not measure WAN throughput.

The dashboard reuses existing status snapshots. No new collectors or configuration keys are required.

## Release 0.4.0

Storage now includes per-host filtering, object-level health, capacity and source age. Tap a pool, dataset, disk, mount or SNMP volume to inspect it. See the storage inventory section of the operations guide for the optional ZFS and SNMP collection tools. The kiosk upgrade does not install them on other hosts.

## Release 0.5.0

The rack console has an industrial spacecraft-inspired dark instrument theme. Phosphor and cyan readouts, segmented utilization gauges, chart grids, and compact rectangular controls preserve the existing 16 views and storage drill-down. The UI uses local fonts and CSS, with no added network dependencies. CPU and memory meters use amber at 75% and red at 90% as visual utilization cues; alert rules are unchanged.

The SNMP storage helper now requests an unused local port for each test exporter and retries up to three times if a bind collision occurs during startup. Copy the updated helper to the Docker host before rerunning it. Existing monitor service ports and credentials remain unchanged by the test.

## Release 0.5.1

The SNMP storage helper automatically probes QNAP Storage Manager, extended and legacy volume tables before falling back to HOST-RESOURCES-MIB. The console handles individual vendor volume names, sizes, free space and reported status. Older appliances may report formatted capacity strings; these are shown verbatim. The helper tests even an unchanged candidate, and never applies a configuration without complete volume data and uptime.

## Release 0.5.2

Storage inventory now keeps pool, dataset, RAID member and SMART disk identities on the collector that produced them. The optional ZFS helper publishes topology, dataset used space and member error counters. A separate SMART helper publishes disk health without sharing the ZFS timestamp. Historical checksum or CRC counters are shown as history. An ONLINE pool with those counters is operational, not completely healthy, and not currently classified as failed. Stale last-known values stay visible and are not treated as current health. Dataset available space is labeled as shared and is not summed.

## Release 0.5.3

QNAP storage inventory now separates HOST-RESOURCES system filesystems from user data volumes and can present storage pools, RAID groups, physical disks and logical volumes when those SNMP tables are collected. The SNMP helper probes QTS 5 and NAS-MIB tables independently and keeps HOST-RESOURCES for internal mounts. Pool, RAID and volume capacities are not summed. RAID or disk health is shown only when the appliance returns those objects.

## Release 0.5.4

QNAP vendor volume capacity is converted to bytes when the appliance reports 1024-byte units that match HOST-RESOURCES user-volume measurements. Truncated volume status such as Warning is shown as WARNING. Capacity pressure, operational health and telemetry freshness remain independent, and a volume above 90% used still reports Low space.

## Release 0.6.0

The console opens on Operations. Deterministic rules evaluate the existing snapshot, persist incidents locally and present evidence, recommended actions and recovery criteria. Missing telemetry stays unknown. Forecasts are withheld when history is insufficient. The kiosk does not execute remediation. See [operational intelligence](intelligence.md).

## Release 0.6.1

Incident recovery now requires fresh normal evidence. Coverage findings keep host scope. CPU temperature uses classified sensors. Non-root and CIFS capacity is evaluated. Forecast identities are validated. See [operational intelligence](intelligence.md).

## Release 0.6.2

Capacity recovery is severity-aware. Confirmed shared-storage relationships keep one primary capacity action. Down QNAP scrapes emit stale evaluations instead of omitting findings. Restore-missing evidence uses a distinct runbook. Operations shows a reconciliation summary. See [operational intelligence](intelligence.md).

## Release 0.6.3

The native service can read private operational policy under DynamicUser. SSH collector installation accepts the Node Exporter default textfile directory. Inference coverage distinguishes HTTP reachability, model inventory and accelerator health. Backend tests install PyYAML from `requirements-dev.txt`. See [operations](operations.md).

## Release 0.6.4

Thermal findings include optional package throttle duration and window percentage. Invalid temperatures stay excluded. Unmeasured accelerator health stays unknown. See [operations](operations.md).

## Release 0.6.5

Dashboard timestamps use America/New_York. Clock offset, timezone inventory and Prometheus outages are evaluated without treating missing measurements as recovery. Private policy is loaded through systemd credentials. See [operations](operations.md).

## Release 0.8.0

Fleet CPU and memory gauges, the Compute view, and observed-cohort coverage are prepared as the display release. Production independent receipt ingestion remains disabled. Production remains 0.7.1 until the operator performs the authorized upgrade. See [release 0.8.0](release-0.8.0.md), [compute aggregation](compute-aggregation.md), and [SUMMA operations](summa-1228.md).

## Release 0.7.1

Incident detail answers the operational questions. Storage opens on a known-store overview. Scrapes fit the rack display. Independent monitoring and inventory receipts remain fixture-only in production. Production upgrade instructions are in [release 0.7.1](release-0.7.1.md). Isolated preview work after 0.7.1 is documented in [Vigilia operations](vigilia-1228.md).

## Release 0.7.0

The rack display distinguishes fleet operating state, operator maintenance, degraded Prometheus mode, unique incident counts, backup evidence and timezone metadata. Isolated preview uses port 8788. Production upgrade and rollback instructions are in [release 0.7.0](release-0.7.0.md).
