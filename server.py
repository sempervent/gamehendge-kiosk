from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from telemetry import BASE, snapshot

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def operations():
    return snapshot().get("operations") or {}


@app.get("/api/status")
def status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return snapshot()


@app.get("/api/operations")
def operations_view(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return operations()


@app.get("/api/incidents")
def incidents(response: Response, state: str | None = None, limit: int = 50):
    response.headers["Cache-Control"] = "no-store"
    rows = operations().get("incidents") or []
    if state:
        rows = [row for row in rows if row.get("state") == state]
    return {"schema": "gamehendge.incidents.v1", "items": rows[: max(1, min(limit, 100))]}


@app.get("/api/incidents/{incident_id:path}")
def incident(incident_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    for row in operations().get("incidents") or []:
        if row.get("id") == incident_id:
            return row
    raise HTTPException(status_code=404, detail="Incident not found")


@app.get("/api/resources")
def resources(response: Response, limit: int = 100):
    response.headers["Cache-Control"] = "no-store"
    rows = operations().get("resources") or []
    return {"schema": "gamehendge.resources.v1", "items": rows[: max(1, min(limit, 200))]}


@app.get("/api/findings")
def findings(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"schema": "gamehendge.findings.v1", "items": operations().get("queue") or []}


@app.get("/api/forecast")
def forecast(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"schema": "gamehendge.forecast.v1", "items": operations().get("forecasts") or {}}


@app.get("/api/coverage")
def coverage(response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = [
        row
        for row in operations().get("queue") or []
        if row.get("queue") in ("Improve monitoring", "Improve monitoring coverage")
    ]
    return {"schema": "gamehendge.coverage.v1", "items": rows}


@app.get("/api/events")
def events(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"schema": "gamehendge.events.v1", "items": operations().get("events") or []}


@app.get("/api/runbooks")
def runbooks(response: Response):
    response.headers["Cache-Control"] = "no-store"
    from ops_runbooks import load_library

    books = [
        {"id": book["id"], "title": book["title"], "risk": book["risk"]}
        for book in load_library()
    ]
    return {"schema": "gamehendge.runbooks.v1", "items": books}


@app.get("/api/runbooks/{runbook_id}")
def runbook(runbook_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    from ops_runbooks import by_id

    book = by_id(runbook_id)
    if not book:
        raise HTTPException(status_code=404, detail="Runbook not found")
    return book


@app.get("/healthz")
def health():
    return {"console": "0.1.0"}


app.mount("/", StaticFiles(directory=BASE / "dist", html=True), name="console")
