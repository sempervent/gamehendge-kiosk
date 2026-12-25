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
