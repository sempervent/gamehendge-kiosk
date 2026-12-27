import pytest


@pytest.fixture(autouse=True)
def isolate_operator_maintenance_register(monkeypatch, tmp_path):
    monkeypatch.setenv("OPS_MAINTENANCE", str(tmp_path / "maintenance.json"))
