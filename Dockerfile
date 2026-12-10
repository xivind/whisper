# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.12.5 AS uv
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=uv /uv /uvx /bin/
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"

# Run as an unprivileged user. /data is created here and owned by that user, so a new
# named volume mounted on it inherits the ownership.
RUN useradd --system --uid 10001 --no-create-home whisper \
    && mkdir /data && chown whisper:whisper /data
USER whisper
ARG WHISPER_COMMIT=dev
ENV WHISPER_COMMIT=$WHISPER_COMMIT
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-m", "whisper.healthcheck"]

CMD ["python", "-m", "whisper"]
