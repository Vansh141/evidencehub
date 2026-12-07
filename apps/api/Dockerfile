# EvidenceHub API + worker image (the worker runs the same image with a different command).
# Build from the repo root:  docker build -f apps/api/Dockerfile -t evidencehub-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MODEL_CACHE_DIR=/data/models \
    STORAGE_DIR=/data/storage \
    HF_HUB_DISABLE_PROGRESS_BARS=1

WORKDIR /app

# Dependencies first (cached unless pyproject.toml changes).
COPY apps/api/pyproject.toml apps/api/README.md apps/api/
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('apps/api/pyproject.toml','rb'))['project']['dependencies']))" > /tmp/requirements.txt \
    && pip install -r /tmp/requirements.txt

# Application code. The repo layout is kept (editable install) so that samples/, evals/
# and alembic.ini resolve the same way as in local development.
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY samples samples
COPY evals evals
RUN pip install --no-deps -e apps/api -e apps/worker

# Bake the embedding + reranker models into the image so a fresh container (e.g. after a
# free-tier host wakes up) doesn't download ~150 MB before it can answer.
RUN python -m evidencehub.cli download-models

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data/models /data/storage /app/reports \
    && chown -R app:app /data /app/reports
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

# Hosts such as Render pass the port in $PORT (they also ignore HEALTHCHECK); 8000 otherwise.
CMD ["sh", "-c", "exec uvicorn evidencehub.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
