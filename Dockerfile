# ==============================================================================
# ROMBINES DENTAL CLINIC - PRODUCTION DOCKERFILE
# ==============================================================================
FROM python:3.12-slim

# Prevent Python from writing .pyc files and buffer stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings

WORKDIR /app

# Install system dependencies required for psycopg / Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first for layer caching
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/requirements.txt

# Copy project source code (.dockerignore excludes .env, secrets, and local DBs)
COPY . /app/

# Create non-root application user and writable directories for media/staticfiles
RUN useradd --create-home --shell /bin/bash appuser && \
    mkdir -p /app/staticfiles /app/media /app/backups && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

# Run Gunicorn WSGI server (environment variables injected at runtime via env_file)
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60"]
