FROM python:3.12-slim AS dependencies
WORKDIR /build
COPY requirements.txt .
# An optional corporate CA bundle is mounted only while installing packages.
RUN --mount=type=secret,id=pip_ca,target=/etc/ssl/certs/ca-certificates.crt \
    python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --no-cache-dir -r requirements.txt \
    && /opt/venv/bin/python -m pip check

FROM python:3.12-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 PORT=3000 \
    DB_PATH=/var/lib/apex/leads.sqlite3

WORKDIR /app
RUN install -d -o 10001 -g 10001 -m 0700 /var/lib/apex
COPY --from=dependencies /opt/venv /opt/venv
COPY bot/ bot/
COPY data/knowledge_base.json data/
COPY web/ web/
RUN chmod -R a+rX /app

USER 10001:10001
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import http.client, os; c = http.client.HTTPConnection('127.0.0.1', int(os.environ['PORT']), timeout=3); c.request('GET', '/api/health'); raise SystemExit(c.getresponse().status != 200)"]
CMD ["python", "-m", "bot"]
