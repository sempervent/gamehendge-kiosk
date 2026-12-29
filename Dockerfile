FROM python:3.12-slim
WORKDIR /console
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py telemetry.py stores.py qnap.py ops.py ops_eval.py ops_policy.py ops_resources.py ops_rules.py ops_incidents.py ops_forecast.py ops_runbooks.py ops_time.py ops_maint.py ops_fleet.py ops_gatus.py ops_inventory.py ops_backup.py ops_fixture.py ops_maint_record.py ops_brief.py ops_migration.py ops_handoff.py ops_observe.py ops_compute.py ops-policy.example.json inventory.yaml ./
COPY runbooks/ runbooks/
COPY dist/ dist/
RUN mkdir -p /var/lib/gamehendge-console && chown 65534:65534 /var/lib/gamehendge-console
USER 65534:65534
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8080"]
