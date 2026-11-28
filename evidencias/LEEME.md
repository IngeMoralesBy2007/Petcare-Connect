# Evidencias

| Archivo | Qué demuestra | Requisito |
|---|---|---|
| `pytest-salida.txt` | 95 pruebas en verde (incluye las 4 de integración con PostgreSQL real) | G1 |
| `pytest-sin-postgres.txt` | `python -m pytest -q` sin servidor PostgreSQL: 91 en verde y 4 omitidas | G1 |
| `compose-config.txt` | `docker compose config` válido: 8 servicios, un solo puerto publicado (80), `negocios` con 2 réplicas | C1, C2, B3 |
| `demo-salida.txt` | Recorrido completo por el edge (Traefik real): 401, búsqueda, balanceo entre réplicas, 201, 409, 404 anti-BOLA, estados, degradación, `Deprecation`/`Sunset` | C1–C4, F |
| `traza-distribuida.txt`, `traza-distribuida-post.txt` | Una traza W3C que cruza BFF, solicitudes y negocios | E2 |
| `log-con-trace-id.txt` | Logs JSON con el mismo `trace_id` de la traza | E1 |
| `privacidad-logs.txt` | Teléfono enmascarado y ubicación ausente de logs y trazas | E1, RNF-14 |
| `breaker-transiciones-log.txt` | Estados CLOSED → OPEN → HALF_OPEN → CLOSED en los logs | D3 |
| `caos-resumen.md` y `caos-*.json` | Experimentos de caos con hipótesis, medición y hallazgo | D4 |

## Lo que falta capturar en TU máquina antes de entregar

Estas evidencias se midieron en un laboratorio local con procesos reales y Traefik real, pero **sin Docker** (en el entorno donde se preparó
no hay acceso a Docker Hub). Antes de entregar, ejecuta en tu equipo y guarda aquí:

1. `docker compose up -d --build && docker compose ps` → guarda la salida como `docker-compose-ps.txt` (todos *healthy*).
2. `python -m pytest -q` → guarda la salida como `pytest-mi-maquina.txt`.
3. `scripts/demo.sh` → confirma que reproduce `demo-salida.txt` (en Compose, el puerto directo 8002 NO responde).
4. `docker compose logs otel-collector | tail -50` → captura de una traza llegando al colector.
