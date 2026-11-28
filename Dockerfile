# VeriClaim — multi-stage, non-root, no secrets baked in.
# Build:  docker build -t vericlaim:0.1.0 .
# Run:    docker run -p 8000:8000 --env-file .env vericlaim:0.1.0
FROM python:3.11-slim AS builder
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --upgrade pip && pip install .

FROM python:3.11-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# tesseract is only needed if the ingestion[ocr] path is used; keep the
# base image lean and install it in a separate image variant if required.
RUN groupadd -r vericlaim && useradd -r -g vericlaim vericlaim \
    && mkdir -p /app/data && chown -R vericlaim:vericlaim /app
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin/vericlaim /usr/local/bin/vericlaim
COPY src/ src/
COPY evals/ evals/
USER vericlaim
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["uvicorn", "vericlaim.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
