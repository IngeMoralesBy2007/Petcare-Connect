FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY nucleo ./nucleo
COPY negocios_service ./negocios_service
COPY solicitudes_service ./solicitudes_service
COPY bff_usuario ./bff_usuario
COPY emisor_dev ./emisor_dev
USER app
# El mismo artefacto sirve a todos los servicios: el comando lo fija docker-compose.yml.
CMD ["uvicorn", "negocios_service.main:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
