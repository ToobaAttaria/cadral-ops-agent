FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/huggingface \
    CHROMA_PATH=/app/chroma_db

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
COPY data ./data
RUN python -m backend.rag.ingest
RUN python -c "from backend.rag.retriever import embedding_model, reranker_model; embedding_model(); reranker_model()"

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    ROUTER_MODE=api \
    HF_HOME=/opt/huggingface \
    CHROMA_PATH=/app/chroma_db \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 cadral \
    && useradd --system --uid 10001 --gid cadral --create-home cadral \
    && mkdir -p /app /data \
    && chown -R cadral:cadral /app /data

COPY --from=builder /usr/local /usr/local
COPY --from=builder --chown=cadral:cadral /opt/huggingface /opt/huggingface
COPY --chown=cadral:cadral backend ./backend
COPY --chown=cadral:cadral data ./data
COPY --from=builder --chown=cadral:cadral /app/chroma_db ./chroma_db

USER cadral
EXPOSE 7860

CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
