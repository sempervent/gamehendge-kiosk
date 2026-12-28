# Heimdall migration pilot procedure

This is a plan. It is not authorization to execute. No Compose file, bind mount, fstab entry, Docker data root, named volume, or original `/apps` data was changed.

No existing migration tool was found. This procedure is the migration control for the pilot.

## Confirmed inventory

| Item | Observed value |
| --- | --- |
| Compose project | `heimdall` |
| Compose file | `/apps/heimdall/docker-compose.yaml` |
| Container | `heimdall` |
| Image | `lscr.io/linuxserver/heimdall:latest` |
| Bind | `/apps/heimdall/config` to `/config`, read-write |
| Source footprint | 1.3 MiB |
| Ports | 80 and 443, HTTP 200 at observation |
| Runtime | running, restart `unless-stopped`, started 2026-12-27 15:14 UTC |
| Identity | PUID 1000, PGID 1000, TZ Etc/UTC |
| Named volumes | none |
| Destination | `/srv/containers/heimdall/config` |
| Destination mount | `/dev/sda1` ext4 UUID `86b63d69-c686-46fb-9bbd-d37f067b64ce` at `/srv/containers` |
| Destination free space | 453 GiB |
| fstab | `UUID=86b63d69-c686-46fb-9bbd-d37f067b64ce /srv/containers ext4 defaults,noatime` |
| Backup evidence | missing |
| Original data | retained |

`/apps` is on the root NVMe. The destination SSD is a separate filesystem. Docker data root, named volumes, Prometheus TSDB, and remote storage stay out of this pilot.

## Refuse conditions

Stop immediately if any of these are true:

- `/srv/containers` is not a mountpoint
- `findmnt -n /srv/containers` does not report `/dev/sda1` and UUID `86b63d69-c686-46fb-9bbd-d37f067b64ce`
- free space on `/srv/containers` is less than twice the copy volume
- a readable backup of `/apps/heimdall` has not been recorded
- the operator has not authorized the downtime window

Do not create `/srv/containers/heimdall` on the root filesystem if the SSD is absent.

## Procedure

1. Record source and destination identity.

       findmnt -n /srv/containers
       findmnt -n /
       df -h /apps /srv/containers
       lsblk -o NAME,SIZE,FSTYPE,UUID,MOUNTPOINT /dev/sda /dev/nvme0n1
       awk '$2=="/srv/containers"{print $1,$2,$3,$4}' /etc/fstab

2. Record current Heimdall state.

       docker inspect heimdall --format '{{json .Mounts}} {{.State.Status}}'
       curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:80/
       curl -skS -o /dev/null -w '%{http_code}\n' https://127.0.0.1:443/
       du -sh /apps/heimdall /apps/heimdall/config

3. Create a readable backup copy on an independent destination if one exists. A second directory on Bertha is not an independent backup. Record checksums of the backup. Do not treat the new SSD as recoverability.

4. Copy with permissions preserved to a staging path on the mounted SSD. Leave `/apps/heimdall` in place.

       install -d -m 755 /srv/containers/heimdall
       cp -a /apps/heimdall/config /srv/containers/heimdall/config.staging

5. During an authorized window, stop only the Heimdall container. Expected downtime is the stop, final sync, bind update, and start. Other Bertha services stay running.

       docker compose -f /apps/heimdall/docker-compose.yaml stop heimdall
       rsync -aHAX --delete /apps/heimdall/config/ /srv/containers/heimdall/config/

6. Change only the Heimdall bind from `./config:/config` to `/srv/containers/heimdall/config:/config`. Recreate only the Heimdall container.

7. Verify container project `heimdall`, bind source, ports 80 and 443, config ownership, and a write under `/config`. Confirm `/apps/heimdall` is still present.

8. Roll back by stopping Heimdall, restoring the original bind, starting the container, and repeating the health checks. Keep the destination copy during rollback.

9. Retain original `/apps/heimdall` until a later authorized cleanup.

The console reports migration `planned`. Intended destination configuration is not completion evidence.
