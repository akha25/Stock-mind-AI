# Build from repo root:  docker build -f backend/Dockerfile -t stockmind-api .
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/app/backend:/app/ml
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
COPY ml/requirements.txt ml/requirements.txt
RUN pip install -r ml/requirements.txt
COPY backend backend
COPY ml ml
COPY scripts scripts
COPY supabase supabase
RUN useradd -m -u 10001 app && mkdir -p ml/artifacts ml/reports && chown -R app /app/ml
USER app
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD curl -fsS http://localhost:${PORT:-8000}/health/ready || exit 1
# API by default; the worker uses: python -m app.workers.jobs
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --proxy-headers"]
