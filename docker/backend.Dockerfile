# KNEXUS FastAPI backend. Build from the repository root:
#   docker compose build backend

FROM python:3.12.16-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
# Patched build tools (pip-audit: pip >=26.2, setuptools >=84.1).
RUN pip install --upgrade "pip>=26.2" "setuptools>=84.1"
# CPU-only torch keeps the image small (no CUDA wheels).
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
# Bake the local MiniLM tokenizer/model so the container runs offline.
ENV HF_HOME=/opt/hf
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', revision='main')"

FROM python:3.12.16-slim-bookworm
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend:/app \
    HF_HOME=/opt/hf \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1
# The base image's own /usr/local pip and setuptools are audited too.
RUN python -m pip install --no-cache-dir --disable-pip-version-check --upgrade "pip>=26.2" "setuptools>=84.1"
COPY --from=build /opt/venv /opt/venv
COPY --from=build /opt/hf /opt/hf
WORKDIR /app
COPY alembic.ini /app/alembic.ini
COPY contracts /app/contracts
COPY backend /app/backend
USER 1000:1000
EXPOSE 8002
# One worker: ingestion uses an in-process lock.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002", "--workers", "1", "--no-proxy-headers"]
