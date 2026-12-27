# Twiggy + Genie — single-container deployment (DEC-014/DEC-024 topology).
# One persistent process serves REST + SSE chat + /mcp + the built React
# SPA (same-origin via FRONTEND_DIST_DIR). The Genie -> /mcp loopback
# stays a real HTTP boundary inside the container (settings.mcp_url).
#
# Build (repo root context):  docker build -t twiggy-genie .
# Run:                        docker run -p 8000:8000 --env-file .env twiggy-genie
# Hosting platforms inject PORT; the CMD honours it.

FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim AS runtime
RUN pip install --no-cache-dir uv

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
COPY backend/src ./src
RUN uv sync --frozen --no-dev
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini
COPY backend/scripts ./scripts
# Seeder default path is <repo>/project-docs/dataset (parents[2] of the
# script), so the dataset must land at /app/project-docs/dataset.
COPY project-docs/dataset /app/project-docs/dataset
COPY --from=frontend /app/frontend/dist /app/frontend/dist

ENV FRONTEND_DIST_DIR=/app/frontend/dist \
    PYTHONUNBUFFERED=1 \
    UV_NO_PROGRESS=1

EXPOSE 8000
CMD ["sh", "-c", "exec .venv/bin/uvicorn twiggy_genie.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
