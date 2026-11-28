# Experimentos de caos — resultados medidos

**Entorno de medición:** laboratorio local con procesos reales (no contenedores): 5 servicios FastAPI (`negocios` ×2, `solicitudes`, `bff`, `emisor`),
2 clústeres PostgreSQL 16 (uno por servicio) y **Traefik 3.6.1 real** como edge (rate limit 20 req/s, ráfaga 40; *health check* de réplicas cada 2 s).
Carga: `scripts/carga.py`, **10 peticiones/s** durante 30–40 s por experimento. La falla se inyecta en t = 8 s y se retira en t = 22 s.
Los tiempos de arranque de un proceso son menores que los de un contenedor: en Compose, la recuperación puede tardar algunos segundos más.
**No se ejecutó `docker compose up` en este entorno** (no hay acceso a Docker Hub); Compose se validó con `docker compose config`.

| # | Falla inyectada | Hipótesis (falsable) | Resultado observado | ¿Se cumplió? |
|---|---|---|---|---|
| 1 | Se detiene `solicitudes` (fuente **opcional**) | 100 % de respuestas 200; las degradadas llevan `X-Degradado: solicitudes`; p95 < 2.000 ms | 400 de 400 respuestas **200**; 227 degradadas y declaradas; p95 = 88 ms, máx. 112 ms. Breaker `solicitudes`: OPEN a los 16,0 s, HALF_OPEN a los 31,1 s y CLOSED a los 32,1 s | **Sí** |
| 2 | Se detienen las dos réplicas de `negocios` (fuente **crítica**) | Todas las peticiones fallan con 503 rápido y claro (nada se cuelga) y el sistema vuelve solo | 292 respuestas 503 y 108 respuestas 200; p95 = 101 ms, máx. 118 ms; el último 503 fue en t = 37 s. Breaker `negocios` OPEN a los 23,1 s y CLOSED a los 38,1 s | **Parcial**: falla rápido y vuelve solo, pero la recuperación fue lenta (ver hallazgo) |
| 2b | Igual que 2, con el breaker ajustado (ventana 10 s, reposo 5 s) | El período con 503 se acorta | 200 respuestas 503 y 200 respuestas 200; el último 503 fue en t = 27 s (10 s antes que en el experimento 2). Breaker OPEN a los 14,0 s y CLOSED a los 29,1 s | **Sí** (mejora de 10 s) |
| 3 | Se detiene **una** réplica de `negocios`, por el edge (`/v1/negocios`) | Errores ≤ 5 %, concentrados en los primeros segundos; el resto 200 | 299 respuestas 200 y **1** respuesta 502 (0,33 %); p95 = 9 ms | **Sí** |
| 4 | Se **congelan** las dos réplicas de `negocios` (`SIGSTOP`, equivale a `docker pause`) | Ninguna petición supera el presupuesto de 1.300 ms (2 × (150 + 450) + 100); luego el breaker corta | 173 respuestas 200 (antes y después) y 227 respuestas 503; **máx. 1.020 ms**, p95 = 950 ms. Breaker OPEN a los 16,0 s y CLOSED a los 31,1 s | **Sí** |
| 5 | Se apaga la base PostgreSQL de `negocios` | `live` sigue en 200 y `ready` pasa a 503 en `negocios`; `solicitudes` sigue *ready*; al volver la base, `negocios` se recupera **sin reiniciarse** | `ready`=503 y `live`=200 desde el primer segundo; `solicitudes` siempre 200; `/v1/inicio` = 503. Tras arrancar la base, `ready`=200 en 1 s y `/v1/inicio`=200 a los **2,1 s**, sin reiniciar ningún proceso | **Sí** |

## Hallazgo principal (lo que el experimento reveló)

El breaker original (ventana de 30 s, umbral 50 %, reposo de 15 s) **reaccionaba lento** después de un período sano. En el experimento 2 hicieron falta
~15 s de fallos continuos para que los fallos llegaran al 50 % de la ventana (porque los éxitos anteriores seguían contando), y luego 15 s de reposo
con la dependencia ya recuperada. El usuario vio **29 s** de errores cuando la dependencia estuvo caída unos 16 s.
Durante todo ese tiempo las respuestas fueron rápidas (p95 de 101 ms) porque la falla era inmediata; el problema es de **disponibilidad percibida**, no de latencia.

**Cambio aplicado:** `breaker_ventana_s` 30 → 10 y `breaker_reposo_s` 15 → 5 (experimento 2b). Queda como límite conocido que, con tráfico muy bajo
(menos de 10 peticiones en la ventana), el breaker no abre porque no alcanza la muestra mínima; ahí cada llamada simplemente falla por su propio timeout.

## Archivos de datos

`caos-1-cae-solicitudes.json`, `caos-2-cae-negocios.json`, `caos-2b-cae-negocios-ajustado.json`, `caos-3-cae-una-replica.json`,
`caos-4-negocios-colgado.json`, `caos-5-cae-la-base.json` (serie por segundo de códigos de respuesta y línea de tiempo del breaker),
`breaker-transiciones-log.txt` (logs JSON reales del cambio de estado del breaker).
