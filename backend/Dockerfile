# The API server. Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim AS build
WORKDIR /app
RUN pip install --no-cache-dir uv==0.9.*
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra postgres --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev --extra postgres

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 agentops && mkdir /data && chown agentops /data
WORKDIR /app
COPY --from=build /app /app
USER agentops
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 AGENTOPS_ENVIRONMENT=production AGENTOPS_DATA_DIR=/data
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]
CMD ["agentops-server", "serve", "--host", "0.0.0.0"]
