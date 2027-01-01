FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 emailapi \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin emailapi

COPY email_api/ ./email_api/
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3).close()"]
CMD ["uvicorn", "email_api.app:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8080", "--http", "h11", "--ws", "none", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "32", "--timeout-graceful-shutdown", "60"]
