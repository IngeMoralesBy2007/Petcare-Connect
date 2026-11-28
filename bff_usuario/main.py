"""Servicio COMPUESTO (BFF) para la app del usuario.

Agrega dos servicios core en PARALELO (asyncio.gather) y clasifica sus fuentes:
  * CRÍTICA  — negocios: sin ella la pantalla de inicio no tiene sentido -> 503 si cae.
  * OPCIONAL — solicitudes: si cae, se responde 200 degradado y se DECLARA (campo + cabecera).
Es el único lugar donde se reintenta (solo lecturas idempotentes): breaker( retry( llamada ) ).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Query, Request, Response, Security

from nucleo.config import AjustesBff, cargar
from nucleo.metricas import instalar_metricas
from nucleo.resiliencia import (
    Breaker, CircuitoAbierto, breaker_desde, cliente_http, con_fallback, con_reintento,
)
from nucleo.salud import Salud
from nucleo.seguridad import Identidad, identidad_actual
from nucleo.telemetria import configurar_logs, instrumentar, instrumentar_cliente

log = logging.getLogger("bff")

# Se retransmite SOLO el token (token relay). El `traceparent` lo escribe la instrumentación.
def _cabeceras(request: Request) -> dict[str, str]:
    return {"Authorization": request.headers.get("authorization", "")}


def crear_app(
    exportador=None,
    transporte_negocios: httpx.AsyncBaseTransport | None = None,
    transporte_solicitudes: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    cfg = cargar(AjustesBff)
    salud = Salud({})  # el BFF no tiene base propia: su readiness NO consulta a otros servicios

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        salud.arrancado = True
        yield
        await http_negocios.aclose()
        await http_solicitudes.aclose()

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
    br_negocios: Breaker = breaker_desde(cfg, "negocios")
    br_solicitudes: Breaker = breaker_desde(cfg, "solicitudes")
    reg.medidores["pc_breaker_estado"] = lambda: {
        "negocios": Breaker.CODIGO[br_negocios.estado],
        "solicitudes": Breaker.CODIGO[br_solicitudes.estado],
    }
    app.state.br_negocios, app.state.br_solicitudes = br_negocios, br_solicitudes
    app.state.http_negocios, app.state.http_solicitudes = http_negocios, http_solicitudes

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

    @app.get("/v1/inicio")
    async def inicio(
        request: Request,
        resp: Response,
        lat: float | None = Query(default=None, ge=-90, le=90),
        lng: float | None = Query(default=None, ge=-180, le=180),
        radio_km: float = Query(default=5.0, gt=0, le=50),
        q: str | None = Query(default=None, min_length=2, max_length=60),
        servicio: str | None = Query(default=None, min_length=2, max_length=40),
        yo: Identidad = Security(identidad_actual, scopes=["negocios:leer", "solicitudes:leer"]),
    ) -> dict:
        cab = _cabeceras(request)
        params = {k: v for k, v in dict(lat=lat, lng=lng, radio_km=radio_km, q=q, servicio=servicio).items() if v is not None}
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

    async def _reenviar(request: Request, metodo: str, ruta: str) -> Response:
        """Pasa la petición a solicitudes y devuelve su respuesta tal cual (201/404/409/422...).

        Lecturas: con reintento. Escrituras: UNA vez (no son idempotentes) y con más margen.
        """
        cab = _cabeceras(request)
        cuerpo = await request.body()
        if cuerpo:
            cab["Content-Type"] = "application/json"

        async def una_vez() -> httpx.Response:
            if metodo == "GET":
                r = await http_solicitudes.get(ruta, headers=cab)
            else:
                lectura = httpx.Timeout(connect=cfg.solicitudes_conexion_ms / 1000,
                                        read=cfg.solicitudes_escritura_lectura_ms / 1000, write=1.0, pool=0.2)
                r = await http_solicitudes.request(metodo, ruta, headers=cab, content=cuerpo, timeout=lectura)
            if r.status_code in (502, 503, 504):
                r.raise_for_status()
            return r

        try:
            if metodo == "GET":
                r = await br_solicitudes.llamar(lambda: con_reintento(
                    una_vez, intentos=cfg.reintentos_intentos,
                    base_s=cfg.reintentos_base_ms / 1000, tope_s=cfg.reintentos_tope_ms / 1000))
            else:
                r = await br_solicitudes.llamar(una_vez)
        except (CircuitoAbierto, httpx.HTTPError) as exc:
            log.warning("solicitudes no disponible: %s", type(exc).__name__)
            return Response('{"error":"solicitudes no disponible"}', status_code=503, media_type="application/json")
        return Response(r.content, status_code=r.status_code, media_type="application/json")

    @app.post("/v1/solicitudes", status_code=201)
    async def crear_solicitud(request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:escribir"])) -> Response:
        return await _reenviar(request, "POST", "/v1/solicitudes")

    @app.get("/v1/solicitudes/mias")
    async def mias(request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:leer"])) -> Response:
        return await _reenviar(request, "GET", "/v1/solicitudes/mias")

    @app.get("/v1/solicitudes/recibidas")
    async def recibidas(request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:atender"])) -> Response:
        return await _reenviar(request, "GET", "/v1/solicitudes/recibidas")

    @app.get("/v1/solicitudes/{solicitud_id}")
    async def una(solicitud_id: int, request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:leer"])) -> Response:
        return await _reenviar(request, "GET", f"/v1/solicitudes/{solicitud_id}")

    @app.patch("/v1/solicitudes/{solicitud_id}/estado")
    async def estado(solicitud_id: int, request: Request, yo: Identidad = Security(identidad_actual, scopes=["solicitudes:atender"])) -> Response:
        return await _reenviar(request, "PATCH", f"/v1/solicitudes/{solicitud_id}/estado")

    @app.get("/v0/inicio", deprecated=True)
    async def inicio_v0(resp: Response) -> dict:
        # C4 — Deprecación declarada con cabeceras estándar (RFC 9745 y RFC 8594).
        resp.headers["Deprecation"] = "true"
        resp.headers["Sunset"] = "Thu, 31 Dec 2026 23:59:59 GMT"
        resp.headers["Link"] = '</v1/inicio>; rel="successor-version"'
        return {"negocios": []}

    return app


app = crear_app()
