# DropCatch on a VPS: the unchanged app, started by deploy/vps/vps_server.py (see deploy/vps/README.md).
# Build from the repository root:  docker build -f deploy/vps/Dockerfile -t dropcatch .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    DROPCATCH_DB=/data/dropcatch.db DROPCATCH_HOST=0.0.0.0 DROPCATCH_PORT=3000 \
    DROPCATCH_TRUSTED_PROXIES=*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY dropcatch ./dropcatch
COPY deploy/vps/vps_server.py /app/vps_server.py
RUN pip install . && rm -rf /app/build \
    && useradd --uid 1000 --create-home --shell /usr/sbin/nologin dropcatch \
    && mkdir -p /data/sales /data/backups && chown -R dropcatch:dropcatch /data

USER dropcatch
WORKDIR /data
VOLUME ["/data"]
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:3000/healthz', timeout=4).status == 200 else 1)"
CMD ["python", "/app/vps_server.py", "serve"]
