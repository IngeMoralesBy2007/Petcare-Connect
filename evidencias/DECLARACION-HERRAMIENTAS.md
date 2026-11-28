# Declaración de uso de herramientas

**Estudiante:** _Darien Garcia Morales___________________  **Curso:** Lenguajes de Programación para Aplicaciones de Nube (1534)
**Profesor:** Edgar Humberto Angel Millán  **Proyecto:** PetCare Connect  **Fecha:** _27___ / __11__ / 2026

## Herramientas de IA utilizadas

| Herramienta | Para qué se usó | Qué partes |
|---|---|---|
| Claude (Anthropic), modelo Sonnet 5.5, en modo agente | Generación y revisión de código, pruebas, scripts de carga y caos, diagramas PlantUML y redacción del informe técnico | Repositorio completo (`nucleo/`, servicios, `tests/`, `scripts/`, `docker-compose.yml`), `docs/`, `evidencias/` y el PDF |

## Otras herramientas (sin IA generativa)

Python 3.13, FastAPI, pytest, Docker Compose, Traefik, PostgreSQL, OpenTelemetry, PlantUML, ReportLab.

## Qué decidí yo y qué me propuso la herramienta

- Definí el dominio (intermediario entre usuarios y negocios), el alcance y los requisitos funcionales.
- La IA propuso la arquitectura (BFF, dos servicios core, borde con Traefik), los valores de timeouts, reintentos y breaker, y los
  escribió en código. Los valores se midieron en los experimentos de `evidencias/caos-resumen.md`; uno se ajustó tras el experimento 2.
- Las evidencias (pruebas, trazas, caos) las generó la IA en un laboratorio sin Docker; Las evidencias iniciales (pruebas, trazas, caos) las generó la IA en un laboratorio sin Docker; yo las repetí en mi equipo con docker compose up, docker compose ps, python -m pytest -q y el recorrido de la API (evidencias/pytest-mi-maquina.txt, docker-compose-ps.txt, demo-mi-maquina.txt).

## Compromiso

Revisé el código y puedo explicar y modificar cada parte en la sustentación individual. Declaro que lo anterior es completo y veraz.

Firma: ___Darien Garcia Morales_________________  C.C.: 1044629517____________________
