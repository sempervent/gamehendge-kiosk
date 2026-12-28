# Bertha storage architecture and migration plan

Read-only inventory. No migration, mount change, service shutdown, Docker data-root change, or filesystem formatting was executed.

No existing migration tool or competing migration automation was found in the local infrastructure workstreams.

## Storage domains

| Domain | Current location | Evidence |
| --- | --- | --- |
| A. Operating system | `/dev/nvme0n1p2` ext4, 233 GiB, 82% used, 41 GiB free | `df`, node filesystem metrics |
| B. Application bind-mounted data | `/apps` on the root NVMe, 147 GiB | `du -xh -d1 /apps` |
| C. Docker image and container data root | `/var/lib/docker` on the root NVMe | Docker root remains default; directory is not fully readable by the ops user |
| D. Docker named volumes | `/var/lib/docker/volumes` | `docker system df`: volumes 4.004 GB |
| E. Prometheus TSDB | named volume `monitor_prom_data`, 3.648 GB | Docker volume inspect / earlier `docker system df -v` |
| F. Remote NAS and ZFS | `/mnt/tela` CIFS, `/mnt/icculus` CIFS | Independent of local disks |

Samsung SSD 870 EVO 500 GB:

- Device `/dev/sda`, partition `/dev/sda1`
- ext4, UUID `86b63d69-c686-46fb-9bbd-d37f067b64ce`
- Mounted at `/srv/containers`
- `df` file usage about 2.1 MiB
- Console used figure about 4.68 GiB because size minus available includes reserved blocks
- fstab entry is present

Migrating `/apps` does **not** migrate Docker named volumes or the Prometheus TSDB.

## Application inventory

| Project | Path size | Runtime | Data class |
| --- | --- | --- | --- |
| plex | 120 GiB | plex, jellyfin, tautulli | Bind configs and transcode on `/apps/plex`; media on Tela and icculus |
| hoard | 20 GiB | sonarr, radarr, lidarr, jackett, deluge, ombi, gluetun, flaresolverr, chaptarr, kavita | Configs on `/apps/hoard`; downloads and media on remote shares |
| minecraft | 2.3 GiB | not currently running | Bind data under `/apps/minecraft` |
| minecraft4 | 2.1 GiB | not currently running | Bind data |
| minecraft7 | 692 MiB | not currently running | Bind data |
| minecraft2 | 681 MiB | not currently running | Bind data |
| minecraft8 | 451 MiB | running | `/apps/minecraft8/data` |
| minecraft5 | 405 MiB | not currently running | Bind data |
| minecraft3 | 363 MiB | not currently running | Bind data |
| minecaraft9 | 366 MiB | not currently running | Bind data |
| minecraft6 | 237 MiB | not currently running | Bind data |
| cosmic-architect | 205 MiB | nginx, frontend, backend, two Postgres volumes, Redis volume | Mix of bind and named volumes |
| heimdall | 1.3 MiB | running | `/apps/heimdall/config` |
| monitor | 56 KiB | prometheus, grafana, exporters | Config bind mounts; Prometheus and Grafana data in named volumes |
| metrics | 152 KiB | none observed | Small leftover tree |

Active writers include Plex, Jellyfin, the Hoard stack, Minecraft 8, databases, Prometheus, and Grafana.

Read-only mounts include Jellyfin media, SNMP config, cAdvisor, and node-exporter host paths.

CIFS credentials exist in fstab. They are not reproduced here.

## Staged order

1. Low-risk pilot: `heimdall` or an unused Minecraft tree with no current writer
2. Verify permissions, compose paths, and application health
3. Independent application groups: remaining stopped Minecraft trees, then Hoard configs
4. Larger stateful workloads only after pilot acceptance: Plex configs, cosmic-architect databases, then any Docker data-root or Prometheus volume work under separate authorization

## Reviewed procedure

This procedure is a plan. It is not authorization to execute.

1. Record backup evidence for the pilot tree and confirm restore readability.
2. Verify source `/apps` and destination `/srv/containers` filesystem identity, free space, and mount persistence.
3. Copy the pilot tree with permissions and ACLs preserved. Leave the original in place.
4. Stop only the pilot writers during a planned window, then perform an application-consistent final sync.
5. Update only the pilot bind paths or compose mounts.
6. Start the pilot and verify health, ownership, and write success.
7. Keep the original data until a later authorized cleanup.
8. Roll back by restoring the original bind path and restarting the pilot.

Do not delete original application data as part of initial migration acceptance.

Docker data-root migration and Prometheus volume migration are separate later projects. They require their own backup, downtime, and rollback plans.
