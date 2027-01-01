FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

FROM python:3.13-slim
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
COPY --from=build /app/.venv .venv
COPY ruckus_one.py pyproject.toml LICENSE ./
USER 65534:65534
ENTRYPOINT ["python", "/app/ruckus_one.py"]
