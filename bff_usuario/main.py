"""Servicio COMPUESTO (BFF) para la app web del usuario.

Único punto de entrada para el cliente (C1):
  * Sirve la interfaz web gráfica en `/` (mapa interactivo + GPS del dispositivo).
  * Agrega `negocios` (fuente CRÍTICA) y `solicitudes` (fuente OPCIONAL) en PARALELO (`/v1/inicio`).
  * Expone rutas `/v1/negocios*`, `/v1/solicitudes*` y `/v1/geocodificar` con `token relay`.
  * Es la única capa donde se reintenta (solo GET idempotentes): `breaker( retry( llamada ) )`.
"""

from __future__ import annotations

import asyncio
import logging
import pathlib
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Query, Request, Response, Security
from fastapi.responses import FileResponse

from bff_usuario.geocoder import geocodificar
from nucleo.config import AjustesBff, cargar
from nucleo.metricas import instalar_metricas
from nucleo.resiliencia import (
    Breaker, CircuitoAbierto, breaker_desde, cliente_http, con_fallback, con_reintento,
)
from nucleo.salud import Salud
from nucleo.seguridad import Identidad, identidad_actual
from nucleo.telemetria import configurar_logs, instrumentar, instrumentar_cliente

log = logging.getLogger("bff")
STATIC_INDEX = pathlib.Path(__file__).resolve().parent / "static" / "index.html"


# Se retransmite SOLO el token (token relay). El `traceparent` lo escribe la instrumentación.
def _cabeceras(request: Request) -> dict[str, str]:
    return {"Authorization": request.headers.get("authorization", "")}


def crear_app(
    exportador=None,
    transporte_negocios: httpx.AsyncBaseTransport | None = None,
    transporte_solicitudes: httpx.AsyncBaseTransport | None = None,
    transporte_geocoder: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    cfg = cargar(AjustesBff)
    salud = Salud({})  # el BFF no tiene base propia: su readiness NO consulta a otros servicios

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        salud.arrancado = True
        yield
        await http_negocios.aclose()
        await http_solicitudes.aclose()
        if http_geocoder is not None:
            await http_geocoder.aclose()

    app = FastAPI(title="bff-usuario", version="2.0.0", lifespan=lifespan)
    app.include_router(salud.router)
    configurar_logs()
    prov = instrumentar(app, "bff-usuario", exportador, cfg.trazas_consola)
    reg = instalar_metricas(app, "bff-usuario")

    # D1 — un cliente (pool) y un breaker POR dependencia.
    http_negocios = instrumentar_cliente(
        cliente_http(cfg.url_negocios, cfg.negocios_conexion_ms, cfg.negocios_lectura_ms, transporte=transporte_negocios), prov)
    http_solicitudes = instrumentar_cliente(
        cliente_http(cfg.url_solicitudes, cfg.solicitudes_conexion_ms, cfg.solicitudes_lectura_ms, transporte=transporte_solicitudes), prov)
    http_geocoder: httpx.AsyncClient | None = None
    if cfg.geocoder_url.strip() or transporte_geocoder is not None:
        http_geocoder = instrumentar_cliente(
            cliente_http(
                cfg.geocoder_url.strip() or cfg.url_negocios,
                cfg.geocoder_conexion_ms,
                cfg.geocoder_lectura_ms,
                transporte=transporte_geocoder,
            ),
            prov,
        )

    br_negocios: Breaker = breaker_desde(cfg, "negocios")
    br_solicitudes: Breaker = breaker_desde(cfg, "solicitudes")
    br_geocoder: Breaker = breaker_desde(cfg, "geocoder")
    reg.medidores["pc_breaker_estado"] = lambda: {
        "negocios": Breaker.CODIGO[br_negocios.estado],
        "solicitudes": Breaker.CODIGO[br_solicitudes.estado],
        "geocoder": Breaker.CODIGO[br_geocoder.estado],
    }
    app.state.br_negocios, app.state.br_solicitudes, app.state.br_geocoder = br_negocios, br_solicitudes, br_geocoder
    app.state.http_negocios, app.state.http_solicitudes, app.state.http_geocoder = http_negocios, http_solicitudes, http_geocoder

    async def _leer(cli: httpx.AsyncClient, br: Breaker, ruta: str, cab: dict, params: dict | None = None) -> object:
        """Lectura idempotente: breaker( retry( GET ) ). Solo 5xx/red cuentan como fallo."""

        async def una_vez() -> object:
            r = await cli.get(ruta, headers=cab, params=params)
            r.raise_for_status()
            return r.json()

        return await br.llamar(
            lambda: con_reintento(
                una_vez,
                intentos=cfg.reintentos_intentos,
                base_s=cfg.reintentos_base_ms / 1000,
                tope_s=cfg.reintentos_tope_ms / 1000,
            )
        )

    async def _reenviar(
        cli: httpx.AsyncClient,
        br: Breaker,
        nombre_dep: str,
        request: Request,
        metodo: str,
        ruta: str,
        params: dict | None = None,
        lectura_escritura_ms: int | None = None,
    ) -> Response:
        """Reenvía peticiones al core conservando códigos de negocio (200/201/404/409/422)."""
        cab = _cabeceras(request)
        cuerpo = await request.body()
        if cuerpo:
            cab["Content-Type"] = "application/json"

        async def una_vez() -> httpx.Response:
            if metodo == "GET":
                r = await cli.get(ruta, headers=cab, params=params)
            elif lectura_escritura_ms is not None:
                t_escr = httpx.Timeout(
                    connect=cfg.solicitudes_conexion_ms / 1000,
                    read=lectura_escritura_ms / 1000,
                    write=1.0,
                    pool=0.2,
                )
                r = await cli.request(metodo, ruta, headers=cab, content=cuerpo, timeout=t_escr)
            else:
                r = await cli.request(metodo, ruta, headers=cab, content=cuerpo)
            if r.status_code in (502, 503, 504):
                r.raise_for_status()
            return r

        try:
            if metodo == "GET":
                r = await br.llamar(
                    lambda: con_reintento(
                        una_vez,
                        intentos=cfg.reintentos_intentos,
                        base_s=cfg.reintentos_base_ms / 1000,
                        tope_s=cfg.reintentos_tope_ms / 1000,
                    )
                )
            else:
                r = await br.llamar(una_vez)
        except (CircuitoAbierto, httpx.HTTPError) as exc:
            log.warning("%s no disponible: %s", nombre_dep, type(exc).__name__)
            return Response(
                f'{{"error":"{nombre_dep} no disponible"}}',
                status_code=503,
                media_type="application/json",
            )
        cab_resp = {}
        if "x-instancia" in r.headers:
            cab_resp["X-Instancia"] = r.headers["x-instancia"]
        return Response(r.content, status_code=r.status_code, media_type="application/json", headers=cab_resp)

    @app.get("/", include_in_schema=False)
    async def web_inicio() -> FileResponse:
        return FileResponse(STATIC_INDEX, media_type="text/html; charset=utf-8")

    @app.get("/v1/estado-resiliencia")
    async def estado_resiliencia() -> dict:
        return {
            "servicio": "bff-usuario",
            "breakers": {
                "negocios": br_negocios.estado,
                "solicitudes": br_solicitudes.estado,
                "geocoder": br_geocoder.estado,
            },
            "geocoder_configurado": bool(cfg.geocoder_url.strip()),
            "here_activo": bool(cfg.here_api_key.get_secret_value().strip()),
        }

    @app.get("/v1/geocodificar")
    async def geocodificar_zona(
        q: str = Query(min_length=2, max_length=120),
        _: Identidad = Security(identidad_actual, scopes=["negocios:leer"]),
    ) -> dict:
        return await geocodificar(
            http_geocoder,
            br_geocoder,
            cfg.geocoder_url,
            cfg.here_api_key.get_secret_value(),
            q,
        )

    @app.get("/v1/inicio")
    async def inicio(
        request: Request,
        resp: Response,
        lat: float | None = Query(default=None, ge=-90, le=90),
        lng: float | None = Query(default=None, ge=-180, le=180),
        radio_km: float = Query(default=5.0, gt=0, le=50),
        q: str | None = Query(default=None, min_length=2, max_length=60),
        servicio: str | None = Query(default=None, min_length=2, max_length=40),
        tipo: str | None = Query(default=None),
        yo: Identidad = Security(identidad_actual, scopes=["negocios:leer", "solicitudes:leer"]),
    ) -> dict:
        cab = _cabeceras(request)
        params = {k: v for k, v in dict(lat=lat, lng=lng, radio_km=radio_km, q=q, servicio=servicio, tipo=tipo).items() if v is not None}
        # Fuente CRÍTICA: si falla, el BFF responde 503.
        critica = _leer(http_negocios, br_negocios, "/v1/negocios", cab, params)
        # Fuente OPCIONAL: si falla, se degrada y se declara; el fallback NO inventa datos.
        opcional = con_fallback(
            lambda: _leer(http_solicitudes, br_solicitudes, "/v1/solicitudes/mias", cab),
            lambda exc: {"disponible": False, "motivo": type(exc).__name__},
        )
        # gather: el tiempo total es el de la fuente más lenta, no la suma.
        negocios, solicitudes = await asyncio.gather(critica, opcional, return_exceptions=True)
        if isinstance(negocios, Exception):
            if isinstance(negocios, httpx.HTTPStatusError) and negocios.response.status_code < 500:
                resp.status_code = negocios.response.status_code
                return {"error": "petición rechazada por negocios", "detalle": negocios.response.json()}
            log.warning("fuente critica caida: %s", type(negocios).__name__)
            resp.status_code = 503
            return {"error": "negocios no disponible", "fuente_critica": "negocios"}
        degradado = isinstance(solicitudes, (dict, Exception)) and (
            isinstance(solicitudes, Exception) or solicitudes.get("disponible") is False
        )
        if degradado:
            resp.headers["X-Degradado"] = "solicitudes"
        return {
            "negocios": negocios["items"],  # type: ignore[index]
            "mis_solicitudes": None if degradado else solicitudes,
            "degradado": degradado,
            "fuentes_no_disponibles": ["solicitudes"] if degradado else [],
        }

    # --- Proxy BFF para negocios (el cliente solo necesita la URL del BFF, C1) ---
    @app.get("/v1/negocios")
    async def listar_negocios(
        request: Request,
        lat: float | None = Query(default=None, ge=-90, le=90),
        lng: float | None = Query(default=None, ge=-180, le=180),
        radio_km: float = Query(default=5.0, gt=0, le=50),
        q: str | None = Query(default=None, min_length=2, max_length=60),
        servicio: str | None = Query(default=None, min_length=2, max_length=40),
        tipo: str | None = Query(default=None),
        limite: int = Query(default=20, ge=1, le=50),
        yo: Identidad = Security(identidad_actual, scopes=["negocios:leer"]),
    ) -> Response:
        params = {k: v for k, v in dict(lat=lat, lng=lng, radio_km=radio_km, q=q, servicio=servicio, tipo=tipo, limite=limite).items() if v is not None}
        return await _reenviar(http_negocios, br_negocios, "negocios", request, "GET", "/v1/negocios", params=params)

    @app.get("/v1/negocios/mios")
    async def mis_negocios(request: Request, yo: Identidad = Security(identidad_actual, scopes=["negocios:escribir"])) -> Response:
        return await _reenviar(http_negocios, br_negocios, "negocios", request, "GET", "/v1/negocios/mios")

    @app.get("/v1/negocios/{negocio_id}")
    async def obtener_negocio(negocio_id: int, request: Request, yo: Identidad = Security(identidad_actual, scopes=["negocios:leer"])) -> Response:
        return await _reenviar(http_negocios, br_negocios, "negocios", request, "GET", f"/v1/negocios/{negocio_id}")

    @app.post("/v1/negocios", status_code=201)
    async def crear_negocio(request: Request, yo: Identidad = Security(identidad_actual, scopes=["negocios:escribir"])) -> Response:
        return await _reenviar(http_negocios, br_negocios, "negocios", request, "POST", "/v1/negocios")

    @app.patch("/v1/negocios/{negocio_id}")
    async def actualizar_negocio(negocio_id: int, request: Request, yo: Identidad = Security(identidad_actual, scopes=["negocios:escribir"])) -> Response:
        return await _reenviar(http_negocios, br_negocios, "negocios", request, "PATCH", f"/v1/negocios/{negocio_id}")

    # --- Proxy BFF para solicitudes ---
    @app.post("/v1/solicitudes", status_code=201)
    async def crear_solicitud(request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:escribir"])) -> Response:
        return await _reenviar(
            http_solicitudes, br_solicitudes, "solicitudes", request, "POST", "/v1/solicitudes",
            lectura_escritura_ms=cfg.solicitudes_escritura_lectura_ms,
        )

    @app.get("/v1/solicitudes/mias")
    async def mias(request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:leer"])) -> Response:
        return await _reenviar(http_solicitudes, br_solicitudes, "solicitudes", request, "GET", "/v1/solicitudes/mias")

    @app.get("/v1/solicitudes/recibidas")
    async def recibidas(request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:atender"])) -> Response:
        return await _reenviar(http_solicitudes, br_solicitudes, "solicitudes", request, "GET", "/v1/solicitudes/recibidas")

    @app.get("/v1/solicitudes/{solicitud_id}")
    async def una(solicitud_id: int, request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:leer"])) -> Response:
        return await _reenviar(http_solicitudes, br_solicitudes, "solicitudes", request, "GET", f"/v1/solicitudes/{solicitud_id}")

    @app.patch("/v1/solicitudes/{solicitud_id}/estado")
    async def estado(solicitud_id: int, request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:atender"])) -> Response:
        return await _reenviar(
            http_solicitudes, br_solicitudes, "solicitudes", request, "PATCH", f"/v1/solicitudes/{solicitud_id}/estado",
            lectura_escritura_ms=cfg.solicitudes_escritura_lectura_ms,
        )

    @app.get("/v0/inicio", deprecated=True)
    async def inicio_v0(resp: Response) -> dict:
        # C4 — Deprecación declarada con cabeceras estándar (RFC 9745 y RFC 8594).
        resp.headers["Deprecation"] = "true"
        resp.headers["Sunset"] = "Thu, 31 Dec 2026 23:59:59 GMT"
        resp.headers["Link"] = '</v1/inicio>; rel="successor-version"'
        return {"negocios": []}

    return app


app = crear_app()
