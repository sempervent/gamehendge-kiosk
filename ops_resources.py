"""Normalized resource inventory from configured targets and observed storage rows."""


def resource_id(kind, *parts):
    return ":".join([kind, *[str(part) for part in parts if part not in (None, "")]])


def inventory(snapshot, policy):
    roles = snapshot.get("roles") or {}
    expected_offline = set(policy.get("expectedOffline") or [])
    criticality = policy.get("criticality") or {}
    resources = []
    seen = set()

    def add(item):
        if item["id"] in seen:
            return
        seen.add(item["id"])
        item.setdefault("site", "default")
        item.setdefault("criticality", criticality.get(item.get("host"), "normal"))
        item.setdefault(
            "expectedAvailability",
            "offline" if item.get("host") in expected_offline else "online",
        )
        item.setdefault("maintenance", False)
        item.setdefault("dependencies", [])
        resources.append(item)

    hosts = []
    for target in snapshot.get("targets") or []:
        host = target.get("host")
        job = target.get("job")
        if host and host not in hosts:
            hosts.append(host)
            add(
                {
                    "id": resource_id("host", host),
                    "name": host,
                    "type": "host",
                    "host": host,
                    "role": next((key for key, value in roles.items() if value == host), ""),
                    "sources": [],
                }
            )
        add(
            {
                "id": resource_id("target", host, job),
                "name": f"{host} {job}",
                "type": "target",
                "host": host,
                "parent": resource_id("host", host),
                "sources": [job],
                "state": target.get("state"),
            }
        )
        host_item = next(row for row in resources if row["id"] == resource_id("host", host))
        if job not in host_item["sources"]:
            host_item["sources"].append(job)

    for row in snapshot.get("stores") or []:
        kind = {
            "Pool": "pool",
            "RAID": "raid",
            "Disk": "disk",
            "Member": "disk",
            "Volume": "volume",
            "Filesystem": "filesystem",
            "Mount": "filesystem",
            "Dataset": "dataset",
            "Appliance": "appliance",
            "Source": "collector",
        }.get(row.get("kind"), "resource")
        ident = resource_id(kind, row.get("host"), row.get("name"), row.get("extra"))
        parent = resource_id("host", row.get("host"))
        if row.get("pool"):
            parent = resource_id("pool", row.get("host"), row.get("pool"))
        add(
            {
                "id": ident,
                "name": row.get("name"),
                "type": kind,
                "host": row.get("host"),
                "parent": parent,
                "sources": [row.get("job")],
                "kind": row.get("kind"),
            }
        )
    return resources
