# PetCare Connect — Segundo Parcial, Fundamentos de Arquitectura (código 1419)

Intermediario entre dueños de mascotas y negocios (veterinarias y tiendas): búsqueda por cercanía, servicio o palabra clave,
y solicitudes de contacto que **el negocio** atiende. Este repositorio es el sistema de microservicios del parcial.

## Arranque rápido (requiere Docker con Compose v2)

```bash
cp .env.example .env          # claves de DESARROLLO; cámbialas, no las subas a git
docker compose up -d --build
docker compose ps             # todos "healthy" (la primera vez tarda ~1 min)
scripts/demo.sh               # recorrido completo por el edge (http://localhost)
python -m pytest -q           # 101 pruebas (4 de integración se omiten sin PostgreSQL)
docker compose down -v
```

Si el puerto 80 está ocupado: `PC_PUERTO_EDGE=8080 docker compose up -d` y `scripts/demo.sh http://localhost:8080`.
Para las pruebas locales: `python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt`.

## Sistema

| Pieza | Tipo | Rol |
|---|---|---|
| `edge` (Traefik v3) | Borde | Único puerto publicado; enruta por prefijo; rate limit 20 req/s (ráfaga 40) |
| `negocios` ×2 | Core | Catálogo y búsqueda (haversine + texto `spanish`); dos réplicas balanceadas |
| `solicitudes` | Core | Ciclo ENVIADA → CONTACTADA → CERRADA; consulta a `negocios` con el token del usuario |
| `bff` | Compuesto | `/v1/inicio` agrega negocios (crítica) y solicitudes (opcional) y degrada con honestidad |
| `emisor` | Solo desarrollo | Publica JWKS y emite JWT (sustituye a un IdP real) |
| `db_negocios`, `db_solicitudes` | PostgreSQL 17 | Una base por servicio |
| `otel-collector` | Observabilidad | Recibe trazas OTLP |

Código común en `nucleo/` (config, salud, resiliencia, presupuesto, seguridad, telemetría, métricas).

## Dónde está cada requisito

| Requisito | Dónde |
|---|---|
| ≥2 servicios core, ≥1 BFF | `negocios_service/`, `solicitudes_service/`, `bff_usuario/` |
| Configuración sin secretos en el código | `nucleo/config.py`, `.env.example`, `.gitignore`, prueba `test_semana2_configuracion.py` |
| Salud (live/startup/ready) | `nucleo/salud.py`, `tests/test_semana4_salud.py` |
| Resiliencia: timeouts, reintentos, breaker | `nucleo/resiliencia.py`, `nucleo/presupuesto.py`, `tests/test_semana5_resiliencia.py`, `tests/test_presupuesto.py` |
| Observabilidad: logs con `trace_id`, trazas, RED | `nucleo/telemetria.py`, `nucleo/metricas.py`, `tests/test_semana6_observabilidad.py` |
| Seguridad: JWT/JWKS, scopes, BOLA | `nucleo/seguridad.py`, `tests/test_semana7_seguridad.py` |
| Versionado y deprecación | `/v1` y `/v0/inicio` (`Deprecation`, `Sunset`, `Link`) en `bff_usuario/main.py` |
| Diagramas fuente | `docs/*.puml` (+ imágenes `.png`) |
| Evidencias | `evidencias/` (ver `evidencias/LEEME.md`) |
| Informe técnico (≤12 pág.) | `docs/PetCare_Connect_Documento_Tecnico.pdf` |

## Cómo obtener un token

```bash
curl -s -X POST http://localhost/auth/token -H 'Content-Type: application/json' \
  -d '{"usuario":"ana","clave":"<la de PC_USUARIOS en tu .env>"}'
```
Roles de ejemplo: `ana` (usuario), `beto` (usuario), `luna` (negocio).

## Experimentos de caos

Resultados medidos y su análisis: `evidencias/caos-resumen.md`. Con Compose, la idea de cada uno:
`docker compose stop solicitudes` (falla opcional), `docker compose stop negocios` (falla crítica),
`docker compose pause negocios` (dependencia colgada), `docker compose stop db_negocios` (cae la base).
Generador de carga: `python scripts/carga.py --help`.

## Límites conocidos

- Las evidencias se midieron en un laboratorio con procesos reales y Traefik real, **no** con `docker compose up`
  (el entorno de preparación no alcanzaba Docker Hub). Captura `docker compose ps` en tu máquina (ver `evidencias/LEEME.md`).
- `emisor` es solo para desarrollo; en producción se reemplaza por un IdP (misma validación JWKS, sin cambios en los servicios).
- Con tráfico muy bajo (<10 peticiones en la ventana) el breaker no abre: cada llamada falla por su propio timeout.
- App Android, notificaciones y publicaciones quedan como evolución futura, fuera de este parcial.
