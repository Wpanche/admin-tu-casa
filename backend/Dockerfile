FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
# Pango, HarfBuzz y fuentes para generar los PDF de cartera con WeasyPrint.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY migrations ./migrations
RUN useradd --system --uid 10001 tucasa \
    && mkdir -p /tmp/cache && chmod 1777 /tmp /tmp/cache
# En ECS la raíz es de solo lectura y /tmp es un volumen efímero. Fargate crea ese volumen como
# root con 0755, salvo que la imagen declare el directorio como VOLUME: entonces copia sus permisos.
# Con 1777 el usuario tucasa puede escribir los temporales (openpyxl al generar Excel, WeasyPrint).
VOLUME ["/tmp"]
USER tucasa
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "app.main:crear_app_de_produccion", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
