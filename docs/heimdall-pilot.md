# Heimdall migration pilot plan

This is a plan. It is not authorization to execute. No Compose file, bind mount, fstab entry, Docker data root, or Prometheus volume was changed.

## Inventory confirmation

Heimdall is installed and running on Bertha.

| Item | Observed value |
| --- | --- |
| Compose project | `heimdall` |
| Compose file | `/apps/heimdall/docker-compose.yaml` |
| Container | `heimdall` |
| Image | `lscr.io/linuxserver/heimdall:latest` |
| Bind | `/apps/heimdall/config` to `/config`, read-write |
| Copy volume | 1.3 MiB |
| Ports | 80 and 443 |
| Source filesystem | `/apps` on the root NVMe |
| Destination | `/srv/containers/heimdall` on `/dev/sda1` |
| Destination free space | 453 GiB |
| Destination mount | `UUID=86b63d69-c686-46fb-9bbd-d37f067b64ce` at `/srv/containers`, fstab present |
| Named volumes | none observed for this project |
| Backup evidence | missing |
| Original data | retained |

`/apps` bind-mounted application data, Docker data root, Docker named volumes, Prometheus TSDB, the root filesystem, and remote storage remain separate. This pilot does not migrate those domains.

## Required free space

The copy is 1.3 MiB. `/srv/containers` has 453 GiB free. Keep at least twice the copy volume free after the copy so a rollback copy can remain on the destination during verification.

## Backup evidence

No demonstrated backup or restore test exists for `/apps/heimdall`. Record a readable copy and a restore check before any authorized cutover. A second directory on the same host is not an independent backup.

## Application-consistent copy

1. Record current container health, bind path, ownership, and a file listing of `/apps/heimdall`.
2. Copy `/apps/heimdall` to a staging path on `/srv/containers` with permissions preserved. Leave the original in place.
3. Stop only the Heimdall container during a planned window.
4. Perform a final sync of `/apps/heimdall/config`.
5. Update only the Heimdall bind path.
6. Start Heimdall and verify HTTP response, config ownership, and a write to `/config`.
7. Keep `/apps/heimdall` until a later authorized cleanup.

Downtime is limited to the Heimdall container stop, final sync, bind update, and start. Other Bertha services stay running.

## Verification

- Container is running from Compose project `heimdall`
- Bind source is the destination path
- Ports 80 and 443 respond
- Config files remain owned by the expected user
- Original `/apps/heimdall` is still present

## Rollback

Stop Heimdall, restore the original bind `/apps/heimdall/config`, start the container, and verify the same health checks. Do not delete the destination copy during rollback.

## Dashboard states

The console reports migration `planned`. Completion requires an application-consistent copy, updated bind mounts, service verification, recovery verification, and retained original data. Intended configuration is not completion evidence.
