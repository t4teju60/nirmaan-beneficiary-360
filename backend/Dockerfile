
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy dependency definition and application code
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/app backend/app

# Install Python package
RUN pip install --no-cache-dir -e ./backend

# Copy remaining backend files
COPY backend/ backend/

# Copy datagen directory to /app/datagen
COPY backend/datagen/ datagen/

WORKDIR /app/backend

EXPOSE 8000

# Keep your existing CMD here
