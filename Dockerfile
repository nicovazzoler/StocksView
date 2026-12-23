# Imagen que despliega Coolify. La base SQLite vive en el volumen /data.
# Si Docker Hub limita los pedidos: --build-arg BASE_IMAGE=public.ecr.aws/docker/library/python:3.13-slim
ARG BASE_IMAGE=python:3.13-slim
FROM ${BASE_IMAGE}

RUN pip install --no-cache-dir "uv>=0.11,<0.12"

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    STOCKSVIEW_DB_PATH=/data/stocksview.db

WORKDIR /app

# Primero solo las dependencias: si cambia el código y no el lock, esta capa queda en caché.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend backend
COPY frontend frontend
RUN uv sync --frozen --no-dev

VOLUME /data
EXPOSE 8000

# Docker hace el primer chequeo recién pasado un intervalo, y Coolify no le manda tráfico al
# contenedor nuevo hasta que da bien: con 30 s, cada deploy tardaba medio minuto de más.
HEALTHCHECK --interval=5s --timeout=5s --retries=3 \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"]

CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
