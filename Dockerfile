# syntax=docker/dockerfile:1
# Multi-stage Dockerfile for Blunder Tutor with Stockfish 19

# Stage 1: Fetch official prebuilt Stockfish universal binary
# Stockfish 19+ ships PGO-built universal Linux binaries with runtime CPU
# dispatch (AVX-512/AVX2/BMI2/SSE4.1 on amd64; dotprod/NEON on arm64), avoiding
# slow from-source C++ compilation (especially under QEMU arm64). Running on
# BUILDPLATFORM keeps download/verification native, and pinning the Alpine
# digest prevents upstream base-image rebuilds from busting this cache layer.
FROM --platform=$BUILDPLATFORM alpine:3.21@sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab AS stockfish-fetcher

ARG TARGETARCH
ARG STOCKFISH_VERSION=sf_19
ARG STOCKFISH_SHA256_AMD64=9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f
ARG STOCKFISH_SHA256_ARM64=fe26cfd1d9db4c8af3d21e24d9ff34cacb31c1f940085a7583da11796f2bac01

RUN set -eu; \
    case "$TARGETARCH" in \
        amd64) SF_ARCH="x86-64"; SF_SHA256="$STOCKFISH_SHA256_AMD64" ;; \
        arm64) SF_ARCH="arm64"; SF_SHA256="$STOCKFISH_SHA256_ARM64" ;; \
        *) echo "Unsupported TARGETARCH: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    SF_NAME="stockfish-linux-${SF_ARCH}-universal"; \
    wget -qO /tmp/stockfish.tar.gz \
        "https://github.com/official-stockfish/Stockfish/releases/download/${STOCKFISH_VERSION}/${SF_NAME}.tar.gz"; \
    echo "${SF_SHA256}  /tmp/stockfish.tar.gz" | sha256sum -c -; \
    tar -xzOf /tmp/stockfish.tar.gz "stockfish/${SF_NAME}" > /stockfish; \
    chmod 0755 /stockfish; \
    rm -f /tmp/stockfish.tar.gz

# Stage 2: Build frontend assets
# Output is architecture-independent static assets; build once natively on
# BUILDPLATFORM so multi-arch builds never run npm/Vite under QEMU.
FROM --platform=$BUILDPLATFORM node:26-slim AS frontend-builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci

COPY frontend/ ./frontend/
# Vite config references vendored chessground via alias
COPY blunder_tutor/web/static/vendor/ ./blunder_tutor/web/static/vendor/
RUN npm run build

# Stage 3: Export dependencies to requirements.txt (platform-independent text)
# Pin uv version so weekly upstream releases don't bust deps-exporter and
# python-builder caches.
FROM --platform=$BUILDPLATFORM ghcr.io/astral-sh/uv:0.14.0 AS uv-host

FROM --platform=$BUILDPLATFORM python:3.15-slim AS deps-exporter

COPY --from=uv-host /uv /usr/local/bin/uv

WORKDIR /app

# Only copy lockfile - this layer only changes when dependencies change
COPY uv.lock pyproject.toml ./

# Export dependencies to requirements.txt (no source code needed)
RUN uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt

# Stage 4: Build Python virtual environment
# All runtime dependencies ship manylinux wheels for amd64/arm64 (python-chess
# is pure Python), so no C/C++ compiler toolchain is needed.
FROM python:3.15-slim AS python-builder

ENV UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app

# Copy exported requirements - only changes when dependencies change
COPY --from=deps-exporter /app/requirements.txt ./

# Install dependencies from requirements.txt (no source code dependency)
# This layer is cached unless requirements.txt changes
RUN --mount=type=cache,target=/root/.cache/uv \
    uv venv && \
    uv pip install -r requirements.txt

# Copy application code after dependencies are installed
COPY pyproject.toml uv.lock README.md ./
COPY blunder_tutor ./blunder_tutor
COPY templates ./templates

# Install the project itself (fast - dependencies already installed)
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --no-deps .

# Stage 5: Final runtime image
FROM python:3.15-slim

# Install runtime dependencies (official Stockfish statically links libstdc++)
# Note: cache mounts don't help in final stage since we need to clean up apt lists
# to keep the image small, and cleanup negates the cache benefit
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    && rm -rf /var/lib/apt/lists/*

# Create a non-root user up front so subsequent COPY --chown lands ownership
# in a single layer instead of duplicating /app via a `chown -R` pass.
# Running as root inside the container is dangerous: an RCE in any handler
# would immediately write root-owned files to the bind mount, and any
# future container-escape CVE would land as UID 0 on the host. UID 1000
# is the typical default for host developer accounts so bind-mount
# ownership lines up without chown gymnastics.
RUN groupadd --system --gid 1000 appuser \
    && useradd --system --uid 1000 --gid 1000 --home /app --no-create-home appuser \
    && mkdir -p /app/data \
    && chown appuser:appuser /app /app/data

WORKDIR /app

# Copy Stockfish binary from fetcher
COPY --from=stockfish-fetcher /stockfish /usr/local/bin/stockfish

# Copy Python virtual environment
COPY --from=python-builder --chown=appuser:appuser /app/.venv /app/.venv

# Copy only the application files needed at runtime. Splitting these into
# separate COPYs gives finer cache granularity — e.g. a translation-only
# change won't bust the Python source layer.
COPY --chown=appuser:appuser blunder_tutor /app/blunder_tutor
COPY --chown=appuser:appuser templates /app/templates
COPY --chown=appuser:appuser locales /app/locales
COPY --chown=appuser:appuser fixtures /app/fixtures
COPY --chown=appuser:appuser demo /app/demo
COPY --chown=appuser:appuser alembic /app/alembic
COPY --chown=appuser:appuser alembic.ini main.py /app/

# Copy Vite build output last so frontend-only changes invalidate the
# fewest downstream layers.
COPY --from=frontend-builder --chown=appuser:appuser /app/blunder_tutor/web/static/dist /app/blunder_tutor/web/static/dist

# Set environment variables
ENV PATH="/app/.venv/bin:$PATH"
ENV STOCKFISH_BINARY=/usr/local/bin/stockfish
ENV PYTHONUNBUFFERED=1

USER appuser

EXPOSE 8000

# Health check using dedicated /health endpoint
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://localhost:8000/health || exit 1

# Start the application (run migrations first, then start uvicorn)
CMD ["sh", "-c", "python -m blunder_tutor.migrations && exec python -m uvicorn blunder_tutor.web.app:create_app_factory --factory --host 0.0.0.0 --port 8000"]
