# Multi-stage build for Python backend
FROM python:3.11-slim as builder

# Set working directory
WORKDIR /app

# Install system dependencies (libheif-dev needed for pillow-heif HEIC→JPEG conversion)
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    libpq-dev \
    libheif-dev \
    curl \
    libxmlsec1-dev \
    libxmlsec1-openssl \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
RUN pip install --no-cache-dir poetry==1.8.3

# Copy dependency files (lock file ensures deterministic installs + better Docker cache)
COPY pyproject.toml poetry.lock ./

# Configure poetry to not create virtual env
RUN poetry config virtualenvs.create false

# Install dependencies. MAX_WORKERS=1 + longer timeout serialises the installer
# to avoid flaky PyPI connection resets that surfaced in CI during parallel downloads.
RUN POETRY_INSTALLER_MAX_WORKERS=1 POETRY_REQUESTS_TIMEOUT=120 poetry install --no-dev --no-interaction --no-ansi

# Production stage
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install only runtime dependencies (including fonts for Pillow text rendering, FFmpeg for video overlays, libheif for HEIC images)
RUN apt-get update && apt-get install -y \
    libpq5 \
    curl \
    libgomp1 \
    fonts-dejavu-core \
    ffmpeg \
    libxmlsec1 \
    libxmlsec1-openssl \
    libheif1 \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY ./app ./app
COPY ./alembic ./alembic
COPY ./alembic.ini ./alembic.ini
COPY ./scripts ./scripts
RUN sed -i 's/\r$//' scripts/*.sh
COPY ./migrations ./migrations
COPY ./area_code_to_state_mapping.py ./area_code_to_state_mapping.py
# BCBS alpha-prefix reference CSV — imported into bcbs_prefix_mappings on deploy
# via scripts/import_bcbs_prefix_reference.py. docs/ is not otherwise in the image,
# so bake in just this data file (the script + runbook default to this path).
COPY ./docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv ./docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv

# Create directory for logs
RUN mkdir -p /app/logs

# Create non-root user for security with .ssh directory for Mac Mini fleet key
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app \
    && mkdir -p /home/appuser/.ssh && chown appuser:appuser /home/appuser/.ssh
USER appuser

# Expose ports (8000=API, 8001=LLM worker)
EXPOSE 8000 8001

# Health check (verifies both API worker on 8000 and LLM worker on 8001)
HEALTHCHECK --interval=30s --timeout=30s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health && curl -f http://localhost:8001/llm-worker/health || exit 1

# Run API worker (port 8000) + LLM worker (port 8001)
CMD ["bash", "scripts/start-backend.sh"]
