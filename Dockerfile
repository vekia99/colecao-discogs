# Build multi-stage: builda o frontend (Vite/React) e serve tudo por um único
# processo Python (FastAPI) — um único serviço, sem CORS, sem
# coordenar dois deploys. Uso: docker build -t colecao . && docker run -e DATABASE_URL=... -p 8000:8000 colecao

# --- estágio 1: build do frontend -------------------------------------
FROM node:20-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- estágio 2: runtime da API + arquivos estáticos --------------------
FROM python:3.12-slim AS runtime
WORKDIR /app

# psycopg2-binary já traz o libpq embutido; não precisa de libpq-dev no runtime.
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ backend/
COPY --from=frontend-build /app/frontend/dist frontend/dist

ENV FRONTEND_DIST=/app/frontend/dist
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
