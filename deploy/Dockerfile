# Production image: the React app is built and served by FastAPI, so the whole system is one container.
# Build from the repository root:  az acr build -f deploy/Dockerfile .   (or: docker build -f deploy/Dockerfile .)
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --legacy-peer-deps --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr libgl1 libglib2.0-0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/app backend/app
RUN pip install --no-cache-dir -e "backend"
COPY backend backend
COPY datagen datagen
COPY deploy/start.sh deploy/seed_demo.sh deploy/
COPY --from=web /web/dist /app/static
ENV STATIC_DIR=/app/static UPLOAD_DIR=/data/storage AS_OF_DATE=2025-06-30 PYTHONUNBUFFERED=1
RUN sed -i 's/\r$//' /app/deploy/start.sh /app/deploy/seed_demo.sh \
    && chmod +x /app/deploy/start.sh /app/deploy/seed_demo.sh \
    && useradd --create-home --uid 10001 app && mkdir -p /data/storage && chown -R app /data /app
USER app
EXPOSE 8000
CMD ["./deploy/start.sh"]
