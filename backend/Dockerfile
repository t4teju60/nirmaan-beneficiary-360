FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY app/ ./app/
COPY datagen/ ./datagen/

RUN pip install --no-cache-dir -e .

COPY . .

EXPOSE 8000

# Keep your existing CMD unchanged
CMD ["sh", "-c", "python -m app.cli migrate && python -m app.cli seed-reference && uvicorn app.main:app --host 0.0.0.0 --port 8000"]