"""Servicio CORE: solicitudes de contacto («quiero que este negocio me contacte»).

Responsabilidad única: el ciclo de vida de la solicitud (ENVIADA → CONTACTADA → CERRADA).
No guarda negocios: para saber si un negocio existe o de quién es, se lo pide a la API de
negocios (con el token del usuario, «token relay»). Sin reintentos aquí: el retry vive en
una sola capa (el BFF).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, Security
from pydantic import BaseModel, ConfigDict, Field, field_validator

from nucleo.config import AjustesSolicitudes, cargar
from nucleo.datos import BaseDatos, manejar_base_caida
from nucleo.metricas import instalar_metricas
from nucleo.resiliencia import Breaker, CircuitoAbierto, breaker_desde, cliente_http
from nucleo.salud import Salud
from nucleo.seguridad import Identidad, identidad_actual
from nucleo.telemetria import configurar_logs, instrumentar, instrumentar_cliente
from solicitudes_service.repositorio import (
    ESQUEMA, Duplicada, RepoPostgres, Repositorio, TransicionInvalida, telefono_valido,
)

log = logging.getLogger("solicitudes")


class NuevaSolicitud(BaseModel):
    model_config = ConfigDict(extra="forbid")  # el usuario NO viene en el cuerpo
    negocio_id: int = Field(gt=0)
    servicio: str | None = Field(default=None, min_length=2, max_length=40)
    mensaje: str = Field(min_length=3, max_length=500)
    telefono: str = Field(min_length=7, max_length=20)

    @field_validator("telefono")
    @classmethod
    def _telefono(cls, v: str) -> str:
        if not telefono_valido(v):
            raise ValueError("teléfono inválido")
        return v


class CambioEstado(BaseModel):
    model_config = ConfigDict(extra="forbid")
    estado: Literal["CONTACTADA", "CERRADA"]
    nota: str | None = Field(default=None, max_length=300)


def _para_usuario(f: dict) -> dict:
    return {k: f[k] for k in ("id", "negocio_id", "servicio", "mensaje", "estado", "creada", "actualizada")}


def _para_negocio(f: dict) -> dict:
    # RNF-14: el teléfono solo lo ve el negocio destino.
    return {**_para_usuario(f), "telefono": f["telefono"], "nota_negocio": f["nota_negocio"]}


def crear_app(repo: Repositorio | None = None, exportador=None, transporte_negocios: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    cfg = cargar(AjustesSolicitudes)
    bd: BaseDatos | None = None
    if repo is None:
        bd = BaseDatos(
            cfg.base_datos_url.get_secret_value(),
            ESQUEMA,
            cfg.base_datos_timeout_s,
            cfg.base_datos_max_inactividad_s,
        )
        repo = RepoPostgres(bd)
    salud = Salud({"datos": repo.sonda})  # solo la base PROPIA (nunca «negocios»)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if bd:
            try:
                await bd.pool()
            except Exception as exc:  # noqa: BLE001
                log.warning("base no disponible al arrancar: %s", type(exc).__name__)
        salud.arrancado = True
        yield
        await http_negocios.aclose()
        if bd:
            await bd.cerrar()

    app = FastAPI(title="solicitudes-service", version="1.0.0", lifespan=lifespan)
    app.include_router(salud.router)
    configurar_logs()
    prov = instrumentar(app, "solicitudes-service", exportador, cfg.trazas_consola)
    reg = instalar_metricas(app, "solicitudes-service")
    manejar_base_caida(app)

    # Un cliente y un breaker para SU dependencia (negocios). Timeouts del presupuesto.
    http_negocios = instrumentar_cliente(
        cliente_http(cfg.url_negocios, cfg.negocios_conexion_ms, cfg.negocios_lectura_ms, transporte=transporte_negocios), prov)
    br_negocios: Breaker = breaker_desde(cfg, "negocios")
    reg.medidores["pc_breaker_estado"] = lambda: {"negocios": Breaker.CODIGO[br_negocios.estado]}
    app.state.br_negocios, app.state.http_negocios = br_negocios, http_negocios

    async def _a_negocios(request: Request, ruta: str) -> httpx.Response:
        """GET a negocios con el token del usuario. 404 -> se devuelve; fallo de red -> 503."""
        auth = request.headers.get("authorization", "")

        async def una_vez() -> httpx.Response:
            r = await http_negocios.get(ruta, headers={"Authorization": auth})
            if r.status_code >= 500:
                r.raise_for_status()
            return r

        try:
            return await br_negocios.llamar(una_vez)
        except (CircuitoAbierto, httpx.HTTPError) as exc:
            log.warning("negocios no disponible: %s", type(exc).__name__)
            raise HTTPException(503, "No se pudo verificar el negocio, intenta de nuevo") from exc

    @app.post("/v1/solicitudes", status_code=201)
    async def crear(
        s: NuevaSolicitud, request: Request,
        yo: Identidad = Security(identidad_actual, scopes=["solicitudes:escribir"]),
    ) -> dict:
        r = await _a_negocios(request, f"/v1/negocios/{s.negocio_id}")
        if r.status_code == 404:
            raise HTTPException(404, "Negocio no encontrado")
        if r.status_code != 200:  # 401/403 del vecino: el token no sirve allá
            raise HTTPException(r.status_code, "Negocio no accesible")
        try:
            f = await repo.crear(yo.sub, s.negocio_id, s.servicio, s.mensaje, s.telefono)
        except Duplicada as exc:
            raise HTTPException(409, "Ya tienes una solicitud enviada a este negocio") from exc
        log.info("solicitud %s creada para el negocio %s (tel %s)", f["id"], s.negocio_id, s.telefono)
        return _para_usuario(f)

    @app.get("/v1/solicitudes/mias")
    async def mias(yo: Identidad = Security(identidad_actual, scopes=["solicitudes:leer"])) -> list[dict]:
        return [_para_usuario(f) for f in await repo.de_usuario(yo.sub)]

    @app.get("/v1/solicitudes/recibidas")
    async def recibidas(
        request: Request,
        yo: Identidad = Security(identidad_actual, scopes=["solicitudes:atender"]),
    ) -> list[dict]:
        ids = await _ids_de_mis_negocios(request)
        return [_para_negocio(f) for f in await repo.de_negocios(ids)]

    async def _ids_de_mis_negocios(request: Request) -> list[int]:
        r = await _a_negocios(request, "/v1/negocios/mios")
        if r.status_code != 200:
            raise HTTPException(r.status_code, "No se pudieron consultar tus negocios")
        return [n["id"] for n in r.json()]

    @app.get("/v1/solicitudes/{solicitud_id}")
    async def obtener(
        solicitud_id: int,
        yo: Identidad = Security(identidad_actual, scopes=["solicitudes:leer"]),
    ) -> dict:
        f = await repo.obtener(solicitud_id)
        # Anti-BOLA: la solicitud de otro usuario no existe para ti (404, no 403).
        if f is None or f["usuario"] != yo.sub:
            raise HTTPException(404, "Solicitud no encontrada")
        return _para_usuario(f)

    @app.patch("/v1/solicitudes/{solicitud_id}/estado")
    async def cambiar_estado(
        solicitud_id: int, c: CambioEstado, request: Request,
        yo: Identidad = Security(identidad_actual, scopes=["solicitudes:atender"]),
    ) -> dict:
        f = await repo.obtener(solicitud_id)
        ids = await _ids_de_mis_negocios(request)
        if f is None or f["negocio_id"] not in ids:  # no es solicitud de TUS negocios -> 404
            raise HTTPException(404, "Solicitud no encontrada")
        try:
            nueva = await repo.cambiar_estado(solicitud_id, c.estado, c.nota)
        except TransicionInvalida as exc:
            raise HTTPException(409, f"No se puede pasar de {f['estado']} a {c.estado}") from exc
        return _para_negocio(nueva)

    return app


app = crear_app()
