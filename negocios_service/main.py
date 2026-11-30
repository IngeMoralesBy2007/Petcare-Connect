"""Servicio CORE: negocios (veterinarias y tiendas) y su búsqueda por cercanía y servicio.

Responsabilidad única: el catálogo de negocios. No sabe nada de solicitudes de contacto.
Todo endpoint de negocio exige token (F1) y declara su scope (F2).
"""

from __future__ import annotations

import logging
import socket
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Response, Security

from negocios_service.modelos import CambioNegocio, Negocio, NuevoNegocio, Tipo
from negocios_service.repositorio import Repositorio, RepoPostgres, ESQUEMA
from negocios_service.semilla import SEMILLA
from nucleo.config import AjustesNegocios, cargar
from nucleo.datos import BaseDatos, manejar_base_caida
from nucleo.metricas import instalar_metricas
from nucleo.salud import Salud
from nucleo.seguridad import Identidad, identidad_actual
from nucleo.telemetria import configurar_logs, instrumentar

log = logging.getLogger("negocios")


def _publico(fila: dict, yo: str) -> Negocio:
    return Negocio(**{k: v for k, v in fila.items() if k != "dueno"}, es_mio=fila["dueno"] == yo)


async def _sembrar(repo: Repositorio) -> None:
    if await repo.contar() == 0:
        for nombre, tipo, desc, dire, lat, lng, servicios in SEMILLA:
            await repo.crear("semilla", dict(nombre=nombre, tipo=tipo, descripcion=desc, direccion=dire,
                                             lat=lat, lng=lng, servicios=servicios))
        log.info("semilla cargada: %d negocios", len(SEMILLA))


def crear_app(repo: Repositorio | None = None, exportador=None, sembrar: bool | None = None) -> FastAPI:
    cfg = cargar(AjustesNegocios)  # B1: si falta una variable obligatoria, falla aquí
    bd: BaseDatos | None = None
    if repo is None:
        bd = BaseDatos(
            cfg.base_datos_url.get_secret_value(),
            ESQUEMA,
            cfg.base_datos_timeout_s,
            cfg.base_datos_max_inactividad_s,
        )
        repo = RepoPostgres(bd)
    salud = Salud({"datos": repo.sonda})  # B2: solo la base PROPIA
    quiere_semilla = cfg.cargar_semilla if sembrar is None else sembrar

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            if quiere_semilla:
                await _sembrar(repo)
        except Exception as exc:  # noqa: BLE001 - arrancar aunque la base tarde; ready dirá 503
            log.warning("no se pudo preparar la base al arrancar: %s", type(exc).__name__)
        salud.arrancado = True
        yield
        if bd:
            await bd.cerrar()

    app = FastAPI(title="negocios-service", version="1.0.0", lifespan=lifespan)
    app.include_router(salud.router)
    configurar_logs()
    instrumentar(app, "negocios-service", exportador, cfg.trazas_consola)
    instalar_metricas(app, "negocios-service")
    manejar_base_caida(app)

    @app.get("/v1/negocios")
    async def buscar(
        resp: Response,
        lat: float | None = Query(default=None, ge=-90, le=90),
        lng: float | None = Query(default=None, ge=-180, le=180),
        radio_km: float = Query(default=5.0, gt=0, le=50),
        q: str | None = Query(default=None, min_length=2, max_length=60),
        servicio: str | None = Query(default=None, min_length=2, max_length=40),
        tipo: Tipo | None = None,
        limite: int = Query(default=20, ge=1, le=50),
        yo: Identidad = Security(identidad_actual, scopes=["negocios:leer"]),
    ) -> dict:
        if (lat is None) != (lng is None):
            raise HTTPException(422, "lat y lng deben enviarse juntos")
        # C2: dos llamadas seguidas pueden mostrar dos réplicas distintas.
        resp.headers["X-Instancia"] = cfg.instancia or socket.gethostname()
        filas = await repo.buscar(lat, lng, radio_km, q, servicio, tipo, limite, yo.sub)
        items = [_publico(f, yo.sub) for f in filas]
        return {"items": items, "total": len(items)}

    @app.get("/v1/negocios/mios")
    async def mios(yo: Identidad = Security(identidad_actual, scopes=["negocios:escribir"])) -> list[Negocio]:
        return [_publico(f, yo.sub) for f in await repo.mios(yo.sub)]

    @app.get("/v1/negocios/{negocio_id}")
    async def obtener(
        negocio_id: int,
        yo: Identidad = Security(identidad_actual, scopes=["negocios:leer"]),
    ) -> Negocio:
        f = await repo.obtener(negocio_id)
        # Anti-BOLA: un negocio oculto solo existe para su dueño; para los demás, 404.
        if f is None or (not f["visible"] and f["dueno"] != yo.sub):
            raise HTTPException(404, "Negocio no encontrado")
        return _publico(f, yo.sub)

    @app.post("/v1/negocios", status_code=201)
    async def crear(
        n: NuevoNegocio,
        yo: Identidad = Security(identidad_actual, scopes=["negocios:escribir"]),
    ) -> Negocio:
        # El dueño sale del TOKEN, jamás del cuerpo.
        f = await repo.crear(yo.sub, n.model_dump())
        log.info("negocio %s creado", f["id"])
        return _publico(f, yo.sub)

    @app.patch("/v1/negocios/{negocio_id}")
    async def actualizar(
        negocio_id: int,
        c: CambioNegocio,
        yo: Identidad = Security(identidad_actual, scopes=["negocios:escribir"]),
    ) -> Negocio:
        f = await repo.actualizar(negocio_id, yo.sub, c.model_dump())
        if f is None:  # no existe o no es suyo: misma respuesta (no revela existencia)
            raise HTTPException(404, "Negocio no encontrado")
        return _publico(f, yo.sub)

    return app


app = crear_app()
