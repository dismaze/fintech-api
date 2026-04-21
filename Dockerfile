FROM python:3.12-slim

# Set working directory
WORKDIR /app

# Install dependencies first (separate layer for better caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY main.py .

# Uvicorn is configured via environment variables (see docker-compose.yml)
# CMD is intentionally kept minimal — host/port/workers are injected at runtime
CMD ["sh", "-c", "uvicorn main:app --host ${UVICORN_HOST:-0.0.0.0} --port ${UVICORN_PORT:-8000} --workers ${UVICORN_WORKERS:-1} ${UVICORN_RELOAD:+--reload}"]