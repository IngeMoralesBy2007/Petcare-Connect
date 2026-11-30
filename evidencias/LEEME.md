# Evidencias

| Archivo | Qué demuestra | Requisito |
|---|---|---|
| `pytest-salida.txt` | 95 pruebas en verde en laboratorio (incluye las 4 de integración con PostgreSQL real) | G1 |
| `pytest-sin-postgres.txt` | `python -m pytest -q` sin servidor PostgreSQL: 91 en verde y 4 omitidas (previo a pruebas de Compose) | G1 |
| `compose-config.txt` | `docker compose config` válido: 8 servicios, un solo puerto publicado (80), `negocios` con 2 réplicas | C1, C2, B3 |
| `demo-salida.txt` | Recorrido completo por el edge (Traefik real): 401, búsqueda, balanceo entre réplicas, 201, 409, 404 anti-BOLA, estados, degradación, `Deprecation`/`Sunset` | C1–C4, F |
| `traza-distribuida.txt`, `traza-distribuida-post.txt` | Una traza W3C que cruza BFF, solicitudes y negocios | E2 |
| `log-con-trace-id.txt` | Logs JSON con el mismo `trace_id` de la traza | E1 |
| `privacidad-logs.txt` | Teléfono enmascarado y ubicación ausente de logs y trazas | E1, RNF-14 |
| `breaker-transiciones-log.txt` | Estados CLOSED → OPEN → HALF_OPEN → CLOSED en los logs | D3 |
| `caos-resumen.md` y `caos-*.json` | Experimentos de caos con hipótesis, medición y hallazgo | D4 |

## Capturado en mi máquina (Docker real)

| Archivo | Qué demuestra |
|---|---|
| `docker-compose-ps.txt` | `docker compose up -d --build` y `docker compose ps`: servicios *healthy* y solo `edge` publica el puerto 80 |
| `pytest-mi-maquina.txt` | `python -m pytest -q` en mi equipo |
| `demo-mi-maquina.txt` | `scripts/demo.ps1` contra el edge real en Docker (401, balanceo C2, BOLA, 403, `/v0/inicio`, puertos bloqueados C1 y ráfaga 429 C4) |
| `degradacion-docker.txt` | Prueba real en Docker deteniendo `solicitudes`: `200` con `X-Degradado: solicitudes` y `mis_solicitudes: null` (C3) |
| `verificacion-nube-render.txt` | Verificación completa en producción (Render + Neon) el 30/11/2026: HTTPS, SQL Editor, log JSON con `trace_id`, GitHub Actions y suspensión/degradación en vivo |
| `01-render-servicios-activos.png` | Captura con fecha (30/11/2026) de los 3 servicios (`pc-solicitudes`, `pc-bff`, `pc-negocios`) en Render en estado `Deployed` |
| `02-neon-tabla-negocios.png` | Captura con fecha del SQL Editor de Neon (`pc-negocios`: 7 filas persistidas) |
| `03-neon-tabla-solicitudes.png` | Captura con fecha del SQL Editor de Neon (`pc-solicitudes`: fila persistida) |
| `04-render-logs-trace-id.png` | Captura con fecha de Render Logs (`pc-solicitudes`) con JSON, `trace_id`, `span_id` y teléfono enmascarado (`******9876`) |
| `05-web-ui-incognito.jpg` | Captura con fecha de `https://pc-bff.onrender.com` abierto en ventana de incógnito con mapa Leaflet y GPS |
| `06-github-actions-ci.png` | Captura con fecha de GitHub Actions (`CI — Pruebas y PostgreSQL real`) en verde (`succeeded`) |

> Nota sobre `demo-salida.txt`: fue capturado en el laboratorio previo sin contenedores (donde `solicitudes` corría localmente en `8002`). El aislamiento real de puertos en Docker se verifica en `docker-compose-ps.txt` y `compose-config.txt`.
