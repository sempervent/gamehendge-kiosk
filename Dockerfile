FROM python:3.12-slim
WORKDIR /console
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py telemetry.py stores.py qnap.py inventory.yaml ./
COPY dist/ dist/
USER 65534:65534
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8080"]
