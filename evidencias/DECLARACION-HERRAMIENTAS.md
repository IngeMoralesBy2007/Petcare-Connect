# Declaración de uso de herramientas

**Estudiante:** _Darien Garcia Morales_  **Curso:** Fundamentos de Arquitectura (1419)
**Profesor:** Edgar Humberto Angel Millán  **Proyecto:** PetCare Connect  **Fecha:** 30 / 11 / 2026

## Herramientas de IA utilizadas

| Herramienta | Para qué se usó | Qué partes |
|---|---|---|
| Claude (Anthropic) en modo agente | Generación y revisión inicial del código base, pruebas, scripts de carga/caos y diagramas del Parcial 2 | `nucleo/`, servicios, `tests/`, `scripts/`, `docker-compose.yml`, `docs/` |
| Antigravity (Google DeepMind) | Evolución a producción en la nube (Neon + Render), tolerancia a base dormida, validación PEM/JWKS, interfaz web con GPS + mapa Leaflet, geocodificador `/v1/geocodificar`, GitHub Actions CI y actualización del documento técnico | `nucleo/datos.py`, `nucleo/seguridad.py`, `nucleo/config.py`, `bff_usuario/`, `tools/`, `render.yaml`, `.github/workflows/ci.yml`, `docs/` y `tests/test_produccion_nube.py` |

## Otras herramientas (sin IA generativa)

Python 3.13, FastAPI, Pydantic v2, httpx, asyncpg, PyJWT, OpenTelemetry, pytest, Render, Neon (PostgreSQL 17), Leaflet + OpenStreetMap, PlantUML, ReportLab, GitHub Actions.

## Qué decidí yo y qué propuso la herramienta

- Definí el dominio (intermediario geoespacial entre dueños de mascotas y veterinarias/tiendas), el alcance y los requisitos funcionales y no funcionales.
- Las herramientas de IA ayudaron a estructurar los patrones transversales, el frontend web integrado en el BFF y los artefactos de despliegue en Render y Neon.
- Validé la ejecución completa de pruebas (`python -m pytest -q`) y revisé cada archivo para poder explicar y modificar cualquier línea durante la sustentación en vivo.

## Compromiso

Revisé el código y puedo explicar y modificar cada parte en la sustentación individual. Declaro que lo anterior es completo y veraz.

Firma: _Darien Garcia Morales_  C.C.: 1044629517
