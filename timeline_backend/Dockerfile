FROM python:3.11-slim

# Set environment variables to prevent Python from writing .pyc files & buffer output
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRANSFORMERS_CACHE=/app/.cache/huggingface

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# For the optional legacy ML pipeline (/api/v1/extract), also install requirements-ml.txt
# and pre-cache google/flan-t5-base & all-MiniLM-L6-v2.

COPY app/ ./app/

# Automatically handled by GCP Cloud Run via the $PORT env var, but exposed locally on 8000
EXPOSE 8000

CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
