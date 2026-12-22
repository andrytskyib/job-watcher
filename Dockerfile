# One image: the Angular build served by the FastAPI backend (FRONTEND_DIST), scheduler inside.
# node/python stay on tags so a rebuild picks up security patches (no Renovate here to bump
# digests); uv is build-only and pinned by digest.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx ng build

FROM python:3.12-slim
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490,source=/uv,target=/bin/uv \
    uv sync --frozen --no-dev --no-install-project
COPY backend/app app
COPY backend/alembic alembic
COPY backend/alembic.ini ./
COPY config /app/config
COPY --from=web /web/dist/frontend/browser /app/frontend
RUN useradd --system --uid 10001 app
USER app
# DATABASE_URL has no default: compose.yaml sets it (Postgres, ADR 0011).
ENV PATH=/app/backend/.venv/bin:$PATH \
    APP_ENV=prod \
    CORS_ORIGINS=[] \
    FRONTEND_DIST=/app/frontend
EXPOSE 8000
# One worker: the scheduler and the rate limits live in the process (docs/DEPLOY.md).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --no-proxy-headers --host 0.0.0.0 --port 8000 --workers 1"]
