from fastapi import FastAPI, Response
from fastapi.staticfiles import StaticFiles
from telemetry import BASE, snapshot

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/status")
def status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return snapshot()


@app.get("/healthz")
def health():
    return {"console": "0.1.0"}


app.mount("/", StaticFiles(directory=BASE / "dist", html=True), name="console")
