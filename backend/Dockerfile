# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.12-slim AS runtime

WORKDIR /app

RUN --mount=type=bind,from=builder,source=/wheels,target=/wheels pip install --no-index --no-cache-dir /wheels/*

RUN useradd --create-home --shell /usr/sbin/nologin appuser

COPY . .

# Keep source read-only to the runtime user. Seed ownership for fresh named volumes.
RUN install -d -m 0750 -o appuser -g appuser /app/uploads /app/chroma_data

USER appuser

ENV PORT=8080
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8080') + '/live', timeout=3)"]

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --loop uvloop"]
