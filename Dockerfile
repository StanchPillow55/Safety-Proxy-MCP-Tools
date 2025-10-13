# Multi-stage Dockerfile for Safety-Proxy
# Optimized for production with minimal attack surface
# Security: Non-root user, pinned base images, multi-stage build

# Stage 1: Builder
# Pin to specific Python 3.11-slim digest for reproducibility
FROM python@sha256:8d1ab1abc6b80e79a0aa2e049d03af06572e38957aed48a3ddfddf1f25e69ae8 as builder

# Set build arguments
ARG BUILD_DATE
ARG VCS_REF
ARG VERSION=1.0.0

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    make \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy requirements
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Stage 2: Runtime
# Pin to specific Python 3.11-slim digest for reproducibility
FROM python@sha256:8d1ab1abc6b80e79a0aa2e049d03af06572e38957aed48a3ddfddf1f25e69ae8

# Set metadata labels
LABEL org.opencontainers.image.title="Safety-Proxy" \
      org.opencontainers.image.description="Security proxy for MCP tool calls with AI safety models" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.source="https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools" \
      org.opencontainers.image.licenses="MIT"

# Install runtime dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd -r safetyproxy && useradd -r -g safetyproxy safetyproxy

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Set working directory
WORKDIR /app

# Copy application code
COPY --chown=safetyproxy:safetyproxy . .

# Create necessary directories
RUN mkdir -p /app/artifacts /app/logs && \
    chown -R safetyproxy:safetyproxy /app

# Switch to non-root user
USER safetyproxy

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PROXY_HOST=0.0.0.0 \
    PROXY_PORT=8000

# Default command
CMD ["python", "proxy_server.py"]
