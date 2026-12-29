import json
from pathlib import Path
from io import BytesIO
import urllib.request
import pytest

def run_check(tmp_path, monkeypatch, content, hosts):
    base = Path(__file__).resolve().parent
    code = (base/'manage.sh').read_text().split("<<'PYCONFIG'\n")[1].split('\nPYCONFIG')[0]
    monkeypatch.chdir(tmp_path)
    for f in ['local.py','telemetry.py','stores.py','qnap.py','server.py','ops.py','ops_eval.py','ops_policy.py','ops_resources.py','ops_rules.py','ops_incidents.py','ops_forecast.py','ops_runbooks.py','ops_time.py','ops_maint.py','ops_fleet.py','ops_gatus.py','ops_inventory.py','ops_backup.py','ops_fixture.py','ops_maint_record.py','ops_brief.py','ops_migration.py','ops_handoff.py','ops_observe.py','ops_compute.py','dist']:
        (tmp_path/f).symlink_to(base/f)
    (tmp_path/'.env').write_text(content)
    def response(req,timeout):
        assert req.data.startswith(b'query=up')
        rows=[dict(metric=dict(host=h,job='node-exporter'),value=[123,'1']) for h in hosts]
        return BytesIO(json.dumps(dict(status='success',data=dict(resultType='vector',result=rows))).encode())
    monkeypatch.setattr(urllib.request,'urlopen',response)
    exec(code,{})

example=(Path(__file__).parent/'.env.example').read_text()
real=example.replace('prometheus.example.invalid','localhost').replace('-example','-test')

@pytest.mark.parametrize('data,error',[
    (example,'Example Prometheus'),
    (example.replace('prometheus.example.invalid','localhost'),'Example host'),
    (real,'No healthy matching'),
])
def test_reject(tmp_path,monkeypatch,data,error):
    with pytest.raises(SystemExit,match=error):
        run_check(tmp_path,monkeypatch,data,[])

def test_partial(tmp_path,monkeypatch):
    run_check(tmp_path,monkeypatch,real,['monitor-test'])
