"""Preserve storage identities without exposing arbitrary Prometheus labels."""

from collections import defaultdict

import qnap

FIELDS = {
    "Pool": dict(
        online="zfs_pool_online",
        size="zfs_pool_size_bytes",
        free="zfs_pool_free_bytes",
        allocated="zfs_pool_allocated_bytes",
        state="zfs_pool_state",
        members="kiosk_pool_member_count",
        topology="kiosk_pool_topology",
    ),
    "Dataset": dict(
        available="zfs_dataset_available_bytes",
        used="kiosk_dataset_used_bytes",
    ),
    "Member": dict(
        read="zfs_device_read_errors",
        write="zfs_device_write_errors",
        checksum="zfs_device_checksum_errors",
        present="zfs_device_present",
        memberState="zfs_device_state",
        checksumRise="zfs_device_checksum_errors",
    ),
    "Disk": dict(
        smart="smart_health_passed",
        collected="smart_collect_success",
        pending="smart_pending_sectors",
        hot="smart_temperature_celsius",
        reallocated="smart_reallocated_sectors",
        uncorrectable="smart_offline_uncorrectable",
        hours="smart_power_on_hours",
        crc="smart_udma_crc_errors",
    ),
}
KIND = {key: kind for kind, fields in FIELDS.items() for key in fields}
FS = dict(
    size="size_bytes",
    available="avail_bytes",
    readonly="readonly",
    ioError="device_error",
)
HR = dict(units="AllocationUnits", blocks="Size", usedBlocks="Used")
QNAP = dict(
    size="size_bytes",
    free="free_bytes",
    state="state",
    totalText="size_text",
    freeText="free_text",
)
QNAP_PREFIX = "gamehendge_qnap_volume_"
QNAP_POOL = dict(size="size_bytes", free="free_bytes", status="status", poolId="id")
QNAP_RAID = dict(
    size="size_bytes",
    free="free_bytes",
    state="state",
    level="level",
    raidId="id",
    raidName="name",
)
QNAP_DISK = dict(
    capacity="capacity_bytes",
    temp="temperature",
    tempText="temperature_text",
    status="status",
    smart="smart",
    smartText="smart_text",
    model="model",
    diskId="id",
)
QNAP_SYS = dict(model="model", firmware="firmware", hostname="hostname")
LIVE_KINDS = ("Pool", "Dataset", "Member", "Disk")
CLOCKS = ("storageAt", "zfsAt", "kioskAt", "kioskSmartAt")
STRING_FIELDS = {
    "state",
    "totalText",
    "freeText",
    "level",
    "raidName",
    "tempText",
    "smartText",
    "model",
    "firmware",
    "hostname",
}


def live_metric(kind, key, suffix):
    if kind == "Disk":
        return "gamehendge_kiosk_" + suffix
    if kind == "Pool" and suffix.startswith("kiosk_"):
        return "gamehendge_" + suffix
    if kind == "Dataset" and suffix.startswith("kiosk_"):
        return "gamehendge_" + suffix
    return "gamehendge_kiosk_" + suffix.removeprefix("zfs_")


def queries(disk):
    mount = '{job="node-exporter",fstype=~"zfs|ext[234]|xfs|btrfs|nfs4?|cifs|smb3|f2fs|vfat|exfat|ntfs|fuseblk",mountpoint!~"/(var/lib/(docker|containers|kubelet)|snap)/.*"}'
    fields = {}
    for kind, mapping in FIELDS.items():
        for key, suffix in mapping.items():
            if key == "checksumRise":
                fields[key] = "increase(gamehendge_" + suffix + disk + "[1h])"
                fields["live_" + key] = (
                    "increase(gamehendge_kiosk_device_checksum_errors" + disk + "[1h])"
                )
                continue
            if suffix.startswith("kiosk_"):
                fields["live_" + key] = "gamehendge_" + suffix + disk
                continue
            fields[key] = "gamehendge_" + suffix + disk
            if kind in LIVE_KINDS and key != "online":
                fields["live_" + key] = live_metric(kind, key, suffix) + disk
    qnap_job = '{job="qnap"}'
    return {
        **fields,
        "kioskAt": "gamehendge_kiosk_zfs_success_seconds" + disk,
        "kioskSmartAt": "gamehendge_kiosk_smart_success_seconds" + disk,
        "storageAt": "gamehendge_storage_last_success_seconds" + disk,
        "zfsAt": "gamehendge_zfs_collector_last_success_seconds" + disk,
        "kioskOk": "gamehendge_kiosk_zfs_collect_success" + disk,
        "kioskSmartOk": "gamehendge_kiosk_smart_collect_ok" + disk,
        **{"fs_" + k: "node_filesystem_" + suffix + mount for k, suffix in FS.items()},
        **{
            "qnap_" + k: QNAP_PREFIX + suffix + qnap_job for k, suffix in QNAP.items()
        },
        **{
            "qpool_" + k: "gamehendge_qnap_pool_" + suffix + qnap_job
            for k, suffix in QNAP_POOL.items()
        },
        **{
            "qraid_" + k: "gamehendge_qnap_raid_" + suffix + qnap_job
            for k, suffix in QNAP_RAID.items()
        },
        **{
            "qdisk_" + k: "gamehendge_qnap_disk_" + suffix + qnap_job
            for k, suffix in QNAP_DISK.items()
        },
        **{
            "qsys_" + k: "gamehendge_qnap_" + suffix + qnap_job
            for k, suffix in QNAP_SYS.items()
        },
        **{
            "hr_" + k: "hrStorage" + suffix + qnap_job for k, suffix in HR.items()
        },
    }


def _string_value(metric, key, prefix, mapping):
    label = prefix + mapping[key]
    return metric.get(label, "")


def inventory_rows(rows, targets, mode, now=None):
    configured = {(t["host"], t["job"]) for t in targets}
    records = {}
    clocks = defaultdict(list)
    stats = {}
    for key, m, value in rows:
        host, job = m.get("host"), m.get("job")
        if (host, job) not in configured:
            continue
        pool = m.get("pool") or m.get("zpool") or m.get("pool_name", "")
        if key in CLOCKS:
            clocks[host, pool, key].append(value)
            stats[key] = min(stats.get(key, value), value)
            continue
        if key in ("kioskOk", "kioskSmartOk"):
            stats[key] = value
            continue
        live = key.startswith("live_")
        if live:
            key = key[5:]
        if key.startswith("qnap_"):
            index = m.get("qnapVolumeIndex", "")
            if not index:
                continue
            name = m.get("qnapVolumeName") or ("Volume " + index)
            kind, key, extra = "Volume", key[5:], "QNAP " + index
            if key in ("state", "totalText", "freeText"):
                value = m.get(QNAP_PREFIX + QNAP[key], "")
                if not value:
                    continue
        elif key.startswith("qpool_"):
            index = m.get("qnapPoolIndex", "")
            if not index:
                continue
            pool_id = m.get("qnapPoolID") or index
            name = "Pool " + str(pool_id)
            kind, key, extra = "Pool", key[6:], "QNAP pool " + index
            pool = name
            if key == "status":
                key = "state"
                value = qnap.pool_status_text(value)
                if not value:
                    continue
            elif key == "poolId":
                continue
        elif key.startswith("qraid_"):
            index = m.get("qnapRaidIndex", "")
            if not index:
                continue
            raid_id = m.get("qnapRaidID") or index
            name = m.get("qnapRaidName") or ("RAID " + str(raid_id))
            kind, key, extra = "RAID", key[6:], "QNAP raid " + index
            if key in ("state", "level", "raidName"):
                value = m.get("gamehendge_qnap_raid_" + QNAP_RAID[key], "") or (
                    value if isinstance(value, str) else ""
                )
                if key == "raidName":
                    continue
                if not value:
                    continue
            elif key == "raidId":
                continue
        elif key.startswith("qdisk_"):
            index = m.get("qnapDiskIndex", "")
            if not index:
                continue
            disk_id = m.get("qnapDiskID") or index
            name = m.get("qnapDiskName") or ("Disk " + str(disk_id))
            kind, key, extra = "Disk", key[6:], "QNAP disk " + index
            if key in ("status", "smartText", "tempText", "model"):
                value = m.get("gamehendge_qnap_disk_" + QNAP_DISK[key], "")
                if not value:
                    continue
                if key == "status":
                    value = qnap.disk_status_text(value)
                    key = "state"
                elif key == "smartText":
                    value = qnap.disk_smart_text(value)
                    key = "smartText"
            elif key == "smart":
                value = qnap.disk_smart_text(value)
                key = "smartText"
            elif key == "diskId":
                continue
            elif key == "capacity":
                key = "size"
            elif key == "temp":
                key = "hot"
        elif key.startswith("qsys_"):
            kind, extra = "Appliance", "QNAP"
            name = m.get("host") or "Appliance"
            key = key[5:]
            value = m.get("gamehendge_qnap_" + QNAP_SYS.get(key, key), "")
            if not value:
                continue
        elif key.startswith("hr_"):
            index = m.get("hrStorageIndex", "")
            name = m.get("hrStorageDescr") or ("Volume " + index)
            if not index and not m.get("hrStorageDescr"):
                continue
            klass = qnap.classify_hr(name)
            if klass == "skip":
                continue
            kind = "Volume" if klass == "volume" else "Filesystem"
            key, extra = key[3:], index
        elif key.startswith("fs_"):
            kind, key = "Mount", key[3:]
            name = m.get("mountpoint", "")
            extra = m.get("fstype", "")
            if extra == "zfs":
                extra += " · " + m.get("device", "")
            elif extra in ("cifs", "smb3"):
                device = str(m.get("device") or "").rstrip("/").rstrip("\\")
                share = device.split("/")[-1].split("\\")[-1] if device else ""
                if share:
                    extra += " · share:" + share
        elif key in KIND:
            kind = KIND[key]
            device = next(
                (
                    m[k]
                    for k in ("device", "disk", "dev", "vdev", "drive", "path", "name")
                    if m.get(k)
                ),
                "",
            )
            name = (
                pool
                if kind == "Pool"
                else (m.get("dataset") or m.get("filesystem") or device)
                if kind == "Dataset"
                else device
            )
            extra = pool if kind != "Pool" else ""
            if kind == "Dataset" and not name:
                continue
            if key in ("state", "memberState", "topology"):
                if value != 1 or not (
                    m.get("state") or m.get("health") or m.get("topology")
                ):
                    continue
                value = m.get("state") or m.get("health") or m.get("topology")
                if key != "topology":
                    key = "state"
        else:
            continue
        ident = (host, job, kind, name, extra, live)
        record = records.setdefault(
            ident,
            dict(
                host=host,
                job=job,
                kind=kind,
                name=name or kind,
                extra=extra,
                fields={},
                pool=pool,
                live=live,
            ),
        )
        fields = record["fields"]
        if key in fields and fields[key] != value:
            record["ambiguous"] = True
        fields[key] = value
    hr_sizes = defaultdict(list)
    vendor_sizes = defaultdict(list)
    for r in records.values():
        if r["job"] != "qnap" or r["kind"] != "Volume":
            continue
        fields = r["fields"]
        if r["extra"].startswith("QNAP "):
            if "state" in fields:
                fields["state"] = qnap.volume_state_text(fields["state"]) or fields["state"]
            if isinstance(fields.get("size"), (int, float)):
                vendor_sizes[r["host"]].append(fields["size"])
        elif qnap.user_volume(r["name"]):
            units, blocks = fields.get("units"), fields.get("blocks")
            if (
                isinstance(units, (int, float))
                and isinstance(blocks, (int, float))
                and units > 0
                and blocks > 0
            ):
                hr_sizes[r["host"]].append(units * blocks)
    for host, sizes in vendor_sizes.items():
        factor = qnap.capacity_scale(sizes, hr_sizes.get(host, ()))
        if factor == 1:
            continue
        for r in records.values():
            if (
                r["host"] == host
                and r["kind"] == "Volume"
                and r["extra"].startswith("QNAP ")
            ):
                for key in ("size", "free"):
                    if isinstance(r["fields"].get(key), (int, float)):
                        r["fields"][key] *= factor
    for r in records.values():
        if r["kind"] in ("Mount", "Volume", "Filesystem", "RAID", "Appliance"):
            continue
        if r["kind"] == "Pool" and r["job"] == "qnap":
            continue
        if r["kind"] == "Disk" and r["job"] == "qnap":
            continue

        def clock(key):
            return clocks[r["host"], r["pool"], key] or clocks[r["host"], "", key]

        if r["live"] and r["kind"] == "Disk":
            source = "kioskSmartAt"
        elif r["live"]:
            source = "kioskAt"
        elif r["kind"] == "Disk" or mode == "combined":
            source = "storageAt"
        else:
            source = "zfsAt"
            if mode == "auto" and not clock(source):
                source = "storageAt"
        r["source"] = source
        samples = [
            stamp
            for stamp in clock(source)
            if stamp > 0 and (now is None or stamp <= now + 30)
        ]
        r["at"] = min(samples) if samples else None

    def full_qnap(r):
        f = r["fields"]
        return (
            r["kind"] == "Volume"
            and r["extra"].startswith("QNAP ")
            and (
                (f.get("size", 0) > 0 and 0 <= f.get("free", -1) <= f["size"])
                or (f.get("totalText") and f.get("freeText"))
            )
        )

    vendor_hosts = {r["host"] for r in records.values() if full_qnap(r)}
    selected = {}
    for r in records.values():
        if (
            r["kind"] == "Volume"
            and r["host"] in vendor_hosts
            and not r["extra"].startswith("QNAP ")
        ):
            continue
        key = (
            r["host"],
            r["job"],
            r["kind"],
            r["name"],
            r["extra"] if r["kind"] != "Dataset" else r["pool"],
        )

        def quality(item):
            at = item.get("at")
            fresh = at is not None and (now is None or -30 <= now - at < 900)
            complete = len(item.get("fields") or {})
            return (fresh, item["live"], complete)

        current = selected.get(key)
        if current is None or quality(r) > quality(current):
            selected[key] = r
        elif quality(r) == quality(current) and r["fields"] != current["fields"]:
            merged = dict(current)
            fields = dict(current["fields"])
            for field, value in r["fields"].items():
                if field in fields and fields[field] != value:
                    merged["ambiguous"] = True
                fields[field] = value
            merged["fields"] = fields
            selected[key] = merged
    return list(selected.values()), stats
