# PetCare Connect — Parcial Final (Despliegue en la nube)

Plataforma de microservicios que conecta a dueños de mascotas con negocios cercanos (veterinarias y tiendas) según la ubicación GPS del dispositivo o zona buscada, y gestiona solicitudes de contacto (`ENVIADA → CONTACTADA → CERRADA`).

## Arquitectura en producción (Render + Neon)

| Pieza | Tipo | Rol | Plataforma |
|---|---|---|---|
| `pc-bff` | **Compuesto (BFF + Web UI)** | Único punto de entrada público: sirve la interfaz web con mapa Leaflet (`/`) y GPS del dispositivo, geocodifica (`/v1/geocodificar` con Nominatim OSM / HERE API + fallback), agrega `negocios` (crítica) y `solicitudes` (opcional) en `/v1/inicio` | Render Web Service |
| `pc-negocios` | **Core** | Catálogo geoespacial (Haversine + `tsvector` español sin tildes). Exige JWT RS256 | Render Web Service |
| `pc-solicitudes` | **Core** | Ciclo de vida de solicitudes (`ENVIADA → CONTACTADA → CERRADA`), anti-BOLA y verificación vía API de `negocios` | Render Web Service |
| `db_negocios` | PostgreSQL 17 | Base propia del servicio `negocios` | Neon (Proyecto 1) |
| `db_solicitudes` | PostgreSQL 17 | Base propia del servicio `solicitudes` | Neon (Proyecto 2) |

---

## Guía de despliegue paso a paso (Neon + Render + GitHub)

### 1. Bases de datos en Neon (`neon.com`)
Crea **dos proyectos independientes** en Neon (región US East / Virginia, la misma de Render):
1. `pc-negocios` → copia su cadena `postgresql://usuario:clave@host/neondb?sslmode=require&channel_binding=require`.
2. `pc-solicitudes` → copia su propia cadena de conexión.

> `nucleo/datos.py` normaliza automáticamente `sslmode` y `channel_binding` para `asyncpg`, configura `timeout=30s` y reciclado de conexiones (`240s`) para tolerar el reposo automático de Neon.

### 2. Claves JWT RS256 locales (nunca se suben al repositorio)
Con Python 3.13 y dependencias instaladas (`pip install -r requirements.txt`):
```bash
python tools/emitir_token.py claves
```
Esto crea `.claves/privada.pem` y `.claves/publica.pem` (ignoradas por `.gitignore`) e imprime el valor de una línea para pegar en la variable `PC_JWT_PUBLIC_KEY` de los 3 servicios en Render.

Para generar tokens de prueba o el token de demostración del docente (vigente hasta el 31/12/2026):
```bash
python tools/emitir_token.py token --sub ana --rol usuario
python tools/emitir_token.py token --sub luna --rol negocio
python tools/emitir_token.py token --sub docente --rol docente --minutos 60000
```

### 3. Publicar los 3 servicios en Render (`render.com`)
Puedes importar `render.yaml` como **Blueprint** o crear los servicios manualmente en orden:

1. **`pc-negocios`**
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn negocios_service.main:app --host 0.0.0.0 --port $PORT --no-access-log`
   - Health Check Path: `/health/ready`
   - Env vars: `PC_ENTORNO=prod`, `PC_JWT_ISSUER=https://auth.petcare.local/realms/pc`, `PC_JWT_AUDIENCE=petcare-api`, `PC_JWT_PUBLIC_KEY=<clave>`, `PC_BASE_DATOS_URL=<cadena Neon 1>`
2. **`pc-solicitudes`**
   - Start: `uvicorn solicitudes_service.main:app --host 0.0.0.0 --port $PORT --no-access-log`
   - Health Check Path: `/health/ready`
   - Env vars: `PC_ENTORNO=prod`, `PC_JWT_ISSUER`, `PC_JWT_AUDIENCE`, `PC_JWT_PUBLIC_KEY`, `PC_BASE_DATOS_URL=<cadena Neon 2>`, `PC_URL_NEGOCIOS=<URL https de pc-negocios>`, `PC_NEGOCIOS_CONEXION_MS=15000`, `PC_NEGOCIOS_LECTURA_MS=60000`
3. **`pc-bff`**
   - Start: `uvicorn bff_usuario.main:app --host 0.0.0.0 --port $PORT --no-access-log`
   - Health Check Path: `/health/live`
   - Env vars: `PC_ENTORNO=prod`, `PC_JWT_ISSUER`, `PC_JWT_AUDIENCE`, `PC_JWT_PUBLIC_KEY`, `PC_URL_NEGOCIOS=<URL https>`, `PC_URL_SOLICITUDES=<URL https>`, `PC_GEOCODER_URL=https://nominatim.openstreetmap.org/search` (o HERE API + `PC_HERE_API_KEY`), `PC_PRESUPUESTO_TOTAL_MS=180000`, `PC_NEGOCIOS_CONEXION_MS=15000`, `PC_NEGOCIOS_LECTURA_MS=60000`, `PC_SOLICITUDES_CONEXION_MS=15000`, `PC_SOLICITUDES_LECTURA_MS=60000`, `PC_SOLICITUDES_ESCRITURA_LECTURA_MS=90000`

### 4. Calentar servicios antes de la sustentación
```bash
python tools/calentar.py https://pc-negocios.onrender.com https://pc-solicitudes.onrender.com https://pc-bff.onrender.com
```
*(No ejecutar en bucle continuo para no agotar las 750 horas/mes del plan gratuito).*

---

## Pruebas automatizadas (unitarias + PostgreSQL real)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: . .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
```
Con PostgreSQL real (como en GitHub Actions `.github/workflows/ci.yml`):
```bash
PC_TEST_PG=postgresql://postgres:postgres@localhost:5432 python -m pytest -q
```

## Respaldo local con Docker Compose (Anexo D)

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps
```
