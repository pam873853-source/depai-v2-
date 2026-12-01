# ---------- build frontend
FROM node:20-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---------- runtime backend (FastAPI juga menyajikan frontend/dist)
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data PORT=8000
RUN apt-get update && apt-get install -y --no-install-recommends \
      bash git curl ca-certificates libarchive-tools unar nodejs npm \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY schema.sql ./schema.sql
COPY backend/ ./backend/
COPY --from=web /web/dist ./frontend/dist
RUN useradd -m -u 1001 depai && mkdir -p /data && chown -R depai /data
USER depai
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
