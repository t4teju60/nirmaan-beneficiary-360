FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/app backend/app
RUN pip install --no-cache-dir -e "backend"
COPY ../backend backend
COPY datagen datagen
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "python -m app.cli migrate && python -m app.cli seed-reference && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
