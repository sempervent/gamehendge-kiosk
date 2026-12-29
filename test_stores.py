from stores import inventory_rows


def test_separate_sources_and_disks():
    target = {"host": "one", "job": "node-exporter"}
    rows = [("storageAt", target, 999), ("zfsAt", target, 100)]
    for pool, v in (("a", 0), ("b", 1)):
        rows.extend(
            [
                ("online", dict(target, pool=pool), v),
                ("free", dict(target, pool=pool), v * 100),
            ]
        )
    rows.extend(
        [
            ("smart", dict(target, device="disk0"), 1),
            ("smart", dict(target, device="disk1"), 0),
        ]
    )
    items, _ = inventory_rows(rows, [target], "auto")
    assert len(items) == 4
    assert {i["name"]: i["at"] for i in items} == {
        "a": 100,
        "b": 100,
        "disk0": 999,
        "disk1": 999,
    }
    assert inventory_rows(rows, [target], "combined")[0][0]["at"] == 999
    assert inventory_rows(rows[2:], [target], "dedicated")[0][0]["at"] is None


def test_storage_labels():
    q = dict(host="archive", job="qnap")
    rows = [
        ("hr_" + key, dict(q, hrStorageIndex=index, hrStorageDescr=name), v)
        for index, name in [("1", "Physical memory"), ("2", "Data"), ("3", "Backup")]
        for key, v in [("units", 4096), ("blocks", 80), ("usedBlocks", 0)]
    ]
    n = dict(host="node", job="node-exporter")
    rows.append(
        (
            "fs_available",
            dict(n, mountpoint="/data", device="pool/share", fstype="zfs"),
            100,
        )
    )
    rows.append(("fs_size", dict(n, host="other", mountpoint="/"), 123))
    items, _ = inventory_rows(rows, [q, n], "auto")
    assert [i["name"] for i in items] == ["Data", "Backup", "/data"]
    assert items[0]["fields"]["usedBlocks"] == 0
    assert items[2]["extra"] == "zfs · pool/share"


def test_snmp_module():
    import pytest

    pytest.importorskip("yaml")
    from monitoring.snmp_storage import extend, read_table

    cfg = {"modules": {"test": {"metrics": [{"name": "sysUpTime"}]}}}
    extend(extend(cfg, "test"), "test")
    assert len(cfg["modules"]["test"]["metrics"]) == 4
    assert len(cfg["modules"]["test"]["walk"]) == 4
    lines = [
        "hrStorage" + k + '{hrStorageDescr="Data",hrStorageIndex="3"} ' + str(v)
        for k, v in [("Size", 5), ("Used", 0), ("AllocationUnits", 512)]
    ]
    assert read_table("\n".join(lines)) == ["3"]
    assert not read_table("\n".join(lines[:2]))


def test_independent_writer(monkeypatch):
    from monitoring import zfs_inventory as writer

    monkeypatch.setattr(
        writer,
        "read",
        lambda *args: (
            ["tank\tDEGRADED\t100\t25\t75"] if args[0] == "zpool" else ["tank/data\t24"]
        ),
    )
    assert 'state="DEGRADED"' in writer.collect()
    t = dict(host="node", job="node-exporter")
    m = dict(t, pool="tank")
    rows = [
        ("kioskAt", t, 2000),
        ("zfsAt", t, 1000),
        ("live_state", dict(m, state="DEGRADED"), 1),
        ("online", m, 1),
        ("smart", dict(t, device="d"), 1),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 2001)
    assert len(items) == 2 and items[0]["fields"] == {"state": "DEGRADED"}
    assert items[1]["at"] is None


def test_snmp_free_port_avoids_occupied_listener():
    import socket
    import pytest

    pytest.importorskip("yaml")
    from monitoring.snmp_storage import free_port

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        assert all(free_port() != port for _ in range(3))


def test_snmp_retries_collision_and_cleans_only_test_containers(monkeypatch, tmp_path):
    import io
    from types import SimpleNamespace
    import pytest

    pytest.importorskip("yaml")
    from monitoring import snmp_storage as snmp

    ports = iter([20001, 20002])
    monkeypatch.setattr(snmp, "free_port", lambda: next(ports))
    started, cleaned, requested = [], [], []

    def docker(*args):
        assert args[0] == "run"
        started.append(args[-1])
        return "test-" + str(len(started))

    def subprocess_run(args, **kwargs):
        if args[1] == "logs":
            if args[-1] == "test-1":
                return SimpleNamespace(stdout="", stderr="bind: address already in use")
            return SimpleNamespace(
                stdout="msg=Listening on address=127.0.0.1:20002".replace(
                    "msg=Listening on", 'msg="Listening on"'
                ),
                stderr="",
            )
        assert args[1:3] == ["rm", "-f"]
        cleaned.append(args[-1])

    def urlopen(url, timeout):
        requested.append(url)
        return io.BytesIO(b"sysUpTime 123")

    monkeypatch.setattr(snmp, "docker", docker)
    monkeypatch.setattr(snmp.subprocess, "run", subprocess_run)
    monkeypatch.setattr(snmp, "urlopen", urlopen)
    assert (
        snmp.test_exporter("image", tmp_path / "snmp.yml", "/config.yml", "auth=test")
        == "sysUpTime 123"
    )
    assert len(started) == 2
    assert cleaned == ["test-1", "test-2"]
    assert requested == ["http://127.0.0.1:20002/snmp?auth=test"]


def test_qnap_vendor_rows_and_layouts():
    import pytest

    pytest.importorskip("yaml")
    from monitoring.snmp_storage import extend_qnap, qnap_rows, PREFIX, read_table

    defs = {"modules": {"test": {"metrics": [{"name": "sysUpTime"}]}}}
    extend_qnap(extend_qnap(defs, "test", "extended"), "test", "extended")
    entry = defs["modules"]["test"]
    assert len(entry["metrics"]) == 4 and len(entry["walk"]) == 4
    assert entry["metrics"][1]["oid"] == "1.3.6.1.4.1.24681.1.3.17.1.4"
    assert entry["metrics"][1]["type"] == "gauge"
    lines = [
        PREFIX + 'size_bytes{qnapVolumeIndex="2",qnapVolumeName="Data"} 4096',
        PREFIX + 'free_bytes{qnapVolumeIndex="2",qnapVolumeName="Data"} 0',
        PREFIX
        + 'state{gamehendge_qnap_volume_state="Ready",qnapVolumeIndex="2",qnapVolumeName="Data"} 1',
    ]
    rows = qnap_rows("\n".join(lines))
    assert rows == {
        "2": {"name": "Data", "size_bytes": 4096.0, "free_bytes": 0.0, "state": "Ready"}
    }
    assert not qnap_rows(lines[0])
    assert not read_table(
        "\n".join(
            "hrStorage"
            + k
            + '{hrStorageDescr="Physical memory",hrStorageIndex="1"} '
            + str(v)
            for k, v in (("Size", 10), ("Used", 1), ("AllocationUnits", 512))
        )
    )
    extend_qnap(defs, "test", "legacy")
    assert entry["metrics"][1]["type"] == "DisplayString"
    rows = qnap_rows(
        "\n".join(
            [
                PREFIX
                + 'size_text{qnapVolumeIndex="4",gamehendge_qnap_volume_size_text="7.20 TB"} 1',
                PREFIX
                + 'free_text{qnapVolumeIndex="4",gamehendge_qnap_volume_free_text="2.8 TB"} 1',
            ]
        )
    )
    assert rows["4"]["size_text"] == "7.20 TB"


def test_qnap_vendor_inventory_preferred():
    from stores import QNAP_PREFIX, queries

    t = dict(host="archive", job="qnap")
    ident = dict(t, qnapVolumeIndex="2", qnapVolumeName="Data")
    rows = [
        ("qnap_size", ident, 4096),
        ("qnap_free", ident, 1024),
        ("qnap_state", dict(ident, **{QNAP_PREFIX + "state": "Ready"}), 1),
        ("hr_blocks", dict(t, hrStorageIndex="3", hrStorageDescr="/share/Data"), 8),
        ("qnap_size", dict(ident, host="unconfigured"), 2000),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    names = {(i["kind"], i["name"]) for i in items}
    assert ("Volume", "Data") in names
    assert ("Volume", "/share/Data") not in names
    volume = next(i for i in items if i["name"] == "Data")
    assert volume["fields"] == {
        "size": 4096,
        "free": 1024,
        "state": "Ready",
    }
    assert (
        queries('{job="node-exporter"}')["qnap_size"]
        == QNAP_PREFIX + 'size_bytes{job="qnap"}'
    )


def test_probe_fallback_preserves_original(tmp_path, monkeypatch, capsys):
    import json
    import sys
    import pytest

    yaml = pytest.importorskip("yaml")
    from monitoring import snmp_storage as snmp

    config = tmp_path / "snmp.yml"
    raw = yaml.safe_dump(
        {
            "modules": {
                "base": {
                    "get": ["1.3.6.1.2.1.1.3.0"],
                    "metrics": [{"name": "sysUpTime"}],
                }
            },
            "auths": {"auth": {"version": 3}},
        }
    )
    config.write_text(raw)
    inspect = [
        {
            "Mounts": [
                {
                    "Type": "bind",
                    "Destination": "/etc/snmp_exporter/snmp.yml",
                    "Source": str(config),
                }
            ],
            "Image": "test",
            "Args": [],
        }
    ]
    monkeypatch.setattr(snmp, "docker", lambda *args: json.dumps(inspect))
    results = iter(
        [
            "sysUpTime 7\n",
            "sysUpTime 7\n",
            "sysUpTime 7\n"
            'gamehendge_qnap_volume_size_bytes{qnapVolumeIndex="1"} 2e9\n'
            'gamehendge_qnap_volume_free_bytes{qnapVolumeIndex="1"} 1e9\n',
        ]
    )

    def exporter(*args):
        try:
            return next(results)
        except StopIteration:
            return "sysUpTime 7\n"

    monkeypatch.setattr(snmp, "test_exporter", exporter)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "snmp_storage.py",
            "--module",
            "base",
            "--auth",
            "auth",
            "--container",
            "snmp",
            "--target",
            "example.invalid",
        ],
    )
    snmp.main()
    out = capsys.readouterr().out
    assert "Selected sources:" in out and "extended" in out
    assert config.read_text() == raw


def test_zfs_status_parser_and_dataset_names():
    from monitoring.zfs_inventory import parse_status

    parsed = parse_status(
        [
            "  pool: tank",
            " state: ONLINE",
            "config:",
            "",
            "	NAME        STATE     READ WRITE CKSUM",
            "	tank        ONLINE       0     0     0",
            "	  raidz1-0  ONLINE       0     0     0",
            "	    /dev/disk/by-id/wwn-aaa  ONLINE       0     0     4",
            "	    /dev/disk/by-id/wwn-bbb  ONLINE       0     0     0",
            " scan: scrub repaired 0B in 1 days 07:33:49 with 0 errors on Sun Dec 14 07:57:51 2026",
            "errors: No known data errors",
            "  pool: vault",
            " state: DEGRADED",
            "config:",
            "",
            "	NAME        STATE     READ WRITE CKSUM",
            "	vault       DEGRADED     0     0     0",
            "	  mirror-0  DEGRADED     0     0     0",
            "	    /dev/disk/by-id/wwn-ccc  ONLINE       0     0     0",
            "	    /dev/disk/by-id/wwn-ddd  FAULTED      1     0     0",
        ]
    )
    assert parsed["tank"]["topology"] == ["raidz1-0"]
    assert [m["disk"] for m in parsed["tank"]["members"]] == ["wwn-aaa", "wwn-bbb"]
    assert parsed["tank"]["members"][0]["checksum"] == "4"
    assert parsed["tank"]["errors"] == "No known data errors"
    assert parsed["tank"]["scan"]["state"] == "completed"
    assert parsed["tank"]["scan"]["errors"] == 0
    assert parsed["tank"]["scan"]["timezone"] == "unspecified"
    assert parsed["vault"]["members"][1]["state"] == "FAULTED"


def test_named_datasets_shared_available_and_zero_values():
    t = dict(host="node", job="node-exporter")
    rows = [
        ("kioskAt", t, 2000),
        ("live_state", dict(t, pool="tank", state="ONLINE"), 1),
        ("live_size", dict(t, pool="tank"), 1000),
        ("live_free", dict(t, pool="tank"), 0),
        ("live_allocated", dict(t, pool="tank"), 1000),
        ("live_available", dict(t, pool="tank", dataset="tank"), 0),
        ("live_used", dict(t, pool="tank", dataset="tank"), 800),
        ("live_available", dict(t, pool="tank", dataset="tank/data"), 0),
        ("available", dict(t, pool="tank"), 50),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 2001)
    names = {(i["kind"], i["name"]): i for i in items}
    assert ("Dataset", "Dataset") not in names
    assert names[("Dataset", "tank")]["fields"]["available"] == 0
    assert names[("Dataset", "tank/data")]["fields"]["available"] == 0
    assert names[("Pool", "tank")]["fields"]["free"] == 0


def test_multiple_pools_are_not_merged():
    t = dict(host="node", job="node-exporter")
    rows = [("kioskAt", t, 5000)]
    for pool, size in (("tank", 100), ("vault", 400)):
        rows.extend(
            [
                ("live_state", dict(t, pool=pool, state="ONLINE"), 1),
                ("live_size", dict(t, pool=pool), size),
                ("live_free", dict(t, pool=pool), size // 2),
            ]
        )
    items, _ = inventory_rows(rows, [t], "auto", 5001)
    pools = {i["name"]: i["fields"]["size"] for i in items if i["kind"] == "Pool"}
    assert pools == {"tank": 100, "vault": 400}


def test_fresh_pool_with_stale_smart_and_reverse():
    t = dict(host="node", job="node-exporter")
    rows = [
        ("kioskAt", t, 9000),
        ("storageAt", t, 1000),
        ("live_state", dict(t, pool="tank", state="ONLINE"), 1),
        ("smart", dict(t, disk="wwn-aaa"), 1),
        ("collected", dict(t, disk="wwn-aaa"), 1),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 9010)
    by_kind = {i["kind"]: i for i in items}
    assert by_kind["Pool"]["at"] == 9000
    assert by_kind["Disk"]["at"] == 1000
    rows = [
        ("kioskAt", t, 1000),
        ("kioskSmartAt", t, 9000),
        ("live_state", dict(t, pool="tank", state="ONLINE"), 1),
        ("live_smart", dict(t, disk="wwn-aaa"), 1),
        ("live_collected", dict(t, disk="wwn-aaa"), 1),
        ("smart", dict(t, disk="wwn-aaa"), 0),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 9010)
    disk = next(i for i in items if i["kind"] == "Disk")
    pool = next(i for i in items if i["kind"] == "Pool")
    assert disk["at"] == 9000 and disk["fields"]["smart"] == 1
    assert pool["at"] == 1000


def test_conflicting_timestamps_future_and_duplicate_producers():
    t = dict(host="node", job="node-exporter")
    rows = [
        ("kioskAt", t, 50),
        ("storageAt", t, 9000),
        ("live_state", dict(t, pool="tank", state="ONLINE"), 1),
        ("live_checksum", dict(t, pool="tank", disk="wwn-aaa"), 8),
        ("checksum", dict(t, pool="tank", disk="wwn-aaa"), 8),
        ("state", dict(t, pool="tank", state="ONLINE"), 1),
        ("online", dict(t, pool="tank"), 1),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 100)
    member = next(i for i in items if i["kind"] == "Member")
    pool = next(i for i in items if i["kind"] == "Pool")
    assert member["source"] == "kioskAt" and member["at"] == 50
    assert pool["source"] == "kioskAt"
    future, _ = inventory_rows(
        [
            ("kioskAt", t, 5000),
            ("live_state", dict(t, pool="tank", state="ONLINE"), 1),
        ],
        [t],
        "auto",
        100,
    )
    assert future[0]["at"] is None


def test_missing_pool_metrics_and_partial_disks():
    t = dict(host="node", job="node-exporter")
    items, stats = inventory_rows(
        [("smart", dict(t, disk="wwn-aaa"), 1), ("storageAt", t, 2000)],
        [t],
        "auto",
        2001,
    )
    assert stats["storageAt"] == 2000
    assert all(i["kind"] != "Pool" for i in items)
    assert items[0]["fields"] == {"smart": 1}


def test_checksum_increase_query_present():
    from stores import queries

    q = queries('{job="node-exporter"}')
    assert q["checksumRise"].startswith("increase(")
    assert "gamehendge_kiosk_device_checksum_errors" in q["live_checksumRise"]
    assert q["live_members"].startswith("gamehendge_kiosk_pool_member_count")
    assert "gamehendge_qnap_pool_size_bytes" in q["qpool_size"]
    assert "gamehendge_qnap_raid_state" in q["qraid_state"]
    assert "gamehendge_qnap_disk_capacity_bytes" in q["qdisk_capacity"]


def test_qnap_classifies_host_resources_and_preserves_zero():
    from qnap import classify_hr, parse_capacity_text

    assert classify_hr("Physical memory") == "skip"
    assert classify_hr("/share/CACHEDEV1_DATA") == "volume"
    assert classify_hr("/mnt/ext") == "filesystem"
    assert classify_hr("/proc") == "filesystem"
    assert parse_capacity_text("7.20 TB") == 7.20 * 1000**4
    assert parse_capacity_text("2.8 TiB") == 2.8 * 1024**4
    assert parse_capacity_text("not-a-size") is None
    t = dict(host="archive", job="qnap")
    rows = []
    for index, name, units, blocks, used in (
        ("1", "Physical memory", 1024, 100, 50),
        ("32", "/proc", 4096, 0, 0),
        ("45", "/mnt/ext", 4096, 100, 97),
        ("52", "/share/CACHEDEV1_DATA", 65536, 1000, 400),
        ("37", "/share", 4096, 4096, 0),
    ):
        ident = dict(t, hrStorageIndex=index, hrStorageDescr=name)
        rows.extend(
            [
                ("hr_units", ident, units),
                ("hr_blocks", ident, blocks),
                ("hr_usedBlocks", ident, used),
            ]
        )
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    by_name = {i["name"]: i for i in items}
    assert "Physical memory" not in by_name
    assert by_name["/share/CACHEDEV1_DATA"]["kind"] == "Volume"
    assert by_name["/mnt/ext"]["kind"] == "Filesystem"
    assert by_name["/proc"]["fields"]["blocks"] == 0
    assert by_name["/share"]["kind"] == "Filesystem"


def test_qnap_hierarchy_without_invented_relationships():
    t = dict(host="archive", job="qnap")
    rows = [
        (
            "qpool_size",
            dict(t, qnapPoolIndex="1", qnapPoolID="1"),
            1000,
        ),
        (
            "qpool_free",
            dict(t, qnapPoolIndex="1", qnapPoolID="1"),
            400,
        ),
        (
            "qpool_status",
            dict(t, qnapPoolIndex="1", qnapPoolID="1"),
            0,
        ),
        (
            "qraid_size",
            dict(t, qnapRaidIndex="1", qnapRaidName="rg1"),
            900,
        ),
        (
            "qraid_state",
            dict(
                t,
                qnapRaidIndex="1",
                qnapRaidName="rg1",
                **{"gamehendge_qnap_raid_state": "Degraded"},
            ),
            1,
        ),
        (
            "qdisk_capacity",
            dict(t, qnapDiskIndex="1", qnapDiskName="HDD1"),
            500,
        ),
        (
            "qdisk_status",
            dict(
                t,
                qnapDiskIndex="1",
                qnapDiskName="HDD1",
                **{"gamehendge_qnap_disk_status": "FAILED"},
            ),
            1,
        ),
        (
            "qnap_size",
            dict(t, qnapVolumeIndex="1", qnapVolumeName="Data"),
            800,
        ),
        (
            "qnap_free",
            dict(t, qnapVolumeIndex="1", qnapVolumeName="Data"),
            200,
        ),
        (
            "qnap_state",
            dict(
                t,
                qnapVolumeIndex="1",
                qnapVolumeName="Data",
                **{"gamehendge_qnap_volume_state": "Ready"},
            ),
            1,
        ),
        (
            "qsys_model",
            dict(t, **{"gamehendge_qnap_model": "TS-EXAMPLE"}),
            1,
        ),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    kinds = {i["kind"] for i in items}
    assert kinds >= {"Pool", "RAID", "Disk", "Volume", "Appliance"}
    raid = next(i for i in items if i["kind"] == "RAID")
    disk = next(i for i in items if i["kind"] == "Disk")
    pool = next(i for i in items if i["kind"] == "Pool")
    assert raid["fields"]["state"] == "Degraded"
    assert disk["fields"]["state"] == "FAILED"
    assert pool["fields"]["state"] == "READY"
    assert not raid.get("pool")
    assert not disk.get("pool")


def test_qnap_missing_metrics_and_partial_tables():
    t = dict(host="archive", job="qnap")
    items, _ = inventory_rows(
        [
            (
                "qnap_size",
                dict(t, qnapVolumeIndex="1", qnapVolumeName="Data"),
                800,
            )
        ],
        [t],
        "auto",
        1000,
    )
    volume = next(i for i in items if i["kind"] == "Volume")
    assert volume["fields"] == {"size": 800}
    assert "free" not in volume["fields"]
    empty, _ = inventory_rows([], [t], "auto", 1000)
    assert empty == []


def test_qnap_duplicate_vendor_and_host_resources():
    t = dict(host="archive", job="qnap")
    rows = [
        ("qnap_size", dict(t, qnapVolumeIndex="1", qnapVolumeName="Data"), 4096),
        ("qnap_free", dict(t, qnapVolumeIndex="1", qnapVolumeName="Data"), 1024),
        (
            "hr_units",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            65536,
        ),
        (
            "hr_blocks",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            100,
        ),
        (
            "hr_usedBlocks",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            40,
        ),
        ("hr_units", dict(t, hrStorageIndex="45", hrStorageDescr="/mnt/ext"), 4096),
        ("hr_blocks", dict(t, hrStorageIndex="45", hrStorageDescr="/mnt/ext"), 100),
        ("hr_usedBlocks", dict(t, hrStorageIndex="45", hrStorageDescr="/mnt/ext"), 10),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    names = {(i["kind"], i["name"]) for i in items}
    assert ("Volume", "Data") in names
    assert ("Volume", "/share/CACHEDEV1_DATA") not in names
    assert ("Filesystem", "/mnt/ext") in names


def test_multiple_qnap_pools_and_volumes():
    t = dict(host="archive", job="qnap")
    rows = []
    for index, size in (("1", 1000), ("2", 2000)):
        ident = dict(t, qnapPoolIndex=index, qnapPoolID=index)
        rows.extend([("qpool_size", ident, size), ("qpool_free", ident, size // 2)])
        vid = dict(t, qnapVolumeIndex=index, qnapVolumeName="Vol" + index)
        rows.extend([("qnap_size", vid, size), ("qnap_free", vid, 10)])
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    pools = {i["name"]: i["fields"]["size"] for i in items if i["kind"] == "Pool"}
    volumes = {i["name"]: i["fields"]["size"] for i in items if i["kind"] == "Volume"}
    assert pools == {"Pool 1": 1000, "Pool 2": 2000}
    assert volumes == {"Vol1": 1000, "Vol2": 2000}


def test_qnap_volume_capacity_uses_1024_byte_units_when_hr_matches():
    from qnap import capacity_scale, volume_state_text

    vendor = 122259836176
    hr = 1910318388 * 65536
    assert capacity_scale([vendor], [hr]) == 1024
    assert capacity_scale([hr], [hr]) == 1
    assert capacity_scale([4096], [65536 * 100]) == 1
    assert capacity_scale([vendor], []) == 1
    assert volume_state_text("Warning...") == "WARNING"
    assert volume_state_text("Ready") == "Ready"
    t = dict(host="archive", job="qnap")
    rows = [
        ("qnap_size", dict(t, qnapVolumeIndex="1", qnapVolumeName="tela"), vendor),
        (
            "qnap_free",
            dict(t, qnapVolumeIndex="1", qnapVolumeName="tela"),
            10667119704,
        ),
        (
            "qnap_state",
            dict(
                t,
                qnapVolumeIndex="1",
                qnapVolumeName="tela",
                **{"gamehendge_qnap_volume_state": "Warning..."},
            ),
            1,
        ),
        (
            "hr_units",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            65536,
        ),
        (
            "hr_blocks",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            1910318388,
        ),
        (
            "hr_usedBlocks",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            1743636194,
        ),
        ("hr_units", dict(t, hrStorageIndex="45", hrStorageDescr="/mnt/ext"), 4096),
        ("hr_blocks", dict(t, hrStorageIndex="45", hrStorageDescr="/mnt/ext"), 100),
        ("hr_usedBlocks", dict(t, hrStorageIndex="45", hrStorageDescr="/mnt/ext"), 10),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    names = {(i["kind"], i["name"]) for i in items}
    assert ("Volume", "tela") in names
    assert ("Volume", "/share/CACHEDEV1_DATA") not in names
    assert ("Filesystem", "/mnt/ext") in names
    volume = next(i for i in items if i["name"] == "tela")
    assert volume["fields"]["size"] == vendor * 1024
    assert volume["fields"]["free"] == 10667119704 * 1024
    assert volume["fields"]["state"] == "WARNING"


def test_qnap_volume_capacity_stays_bytes_when_hr_already_matches():
    t = dict(host="archive", job="qnap")
    size = 125194625875968
    rows = [
        ("qnap_size", dict(t, qnapVolumeIndex="1", qnapVolumeName="tela"), size),
        ("qnap_free", dict(t, qnapVolumeIndex="1", qnapVolumeName="tela"), size // 10),
        (
            "hr_units",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            65536,
        ),
        (
            "hr_blocks",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            1910318388,
        ),
        (
            "hr_usedBlocks",
            dict(t, hrStorageIndex="52", hrStorageDescr="/share/CACHEDEV1_DATA"),
            1743636194,
        ),
    ]
    items, _ = inventory_rows(rows, [t], "auto", 1000)
    volume = next(i for i in items if i["name"] == "tela")
    assert volume["fields"]["size"] == size
    assert volume["fields"]["free"] == size // 10
