"""Integración con PostgreSQL REAL. Se omite si no hay servidor (variable PC_TEST_PG).

    PC_TEST_PG=postgresql://postgres@localhost:5432 python -m pytest tests/test_integracion_postgres.py

Comprueba lo que la memoria no puede: el SQL de verdad (haversine, tsvector con unaccent,
índice único parcial y transición atómica de estados) y que la sonda falle si la base no está.
"""
import os
import uuid

import asyncpg
import pytest

from negocios_service import repositorio as neg
from nucleo.datos import BaseDatos
from solicitudes_service import repositorio as sol
from tests.helpers import NEGOCIO

PG = os.environ.get("PC_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="sin PostgreSQL (defina PC_TEST_PG)")


@pytest.fixture
async def dsn():
    nombre = "pc_t_" + uuid.uuid4().hex[:8]
    admin = await asyncpg.connect(f"{PG}/postgres")
    await admin.execute(f'CREATE DATABASE "{nombre}"')
    yield f"{PG}/{nombre}"
    await admin.execute(f'DROP DATABASE "{nombre}" WITH (FORCE)')
    await admin.close()


async def test_negocios_busqueda_real_con_tildes_distancia_y_filtros(dsn):
    bd = BaseDatos(dsn, neg.ESQUEMA)
    repo = neg.RepoPostgres(bd)
    assert await repo.sonda() is True
    await repo.crear("luna", dict(NEGOCIO))
    await repo.crear("luna", {**NEGOCIO, "nombre": "Pet Sur", "descripcion": "Alimento", "tipo": "TIENDA",
                              "lat": 4.50, "lng": -74.10, "servicios": ["comida de perro"]})
    r = await repo.buscar(None, None, 5, "PELUQUERIA", None, None, 20, "ana")
    assert [x["nombre"] for x in r] == ["Veterinaria Luna"]
    cerca = await repo.buscar(4.651, -74.061, 2, None, None, None, 20, "ana")
    assert [x["nombre"] for x in cerca] == ["Veterinaria Luna"] and cerca[0]["distancia_km"] < 1
    todos = await repo.buscar(4.651, -74.061, 50, None, None, None, 20, "ana")
    d = [x["distancia_km"] for x in todos]
    assert d == sorted(d) and len(d) == 2
    assert [x["nombre"] for x in await repo.buscar(None, None, 5, None, "comida de perro", "TIENDA", 20, "a")] == ["Pet Sur"]
    # la distancia de SQL coincide con la de Python (haversine)
    assert abs(todos[1]["distancia_km"] - round(neg.distancia_km(4.651, -74.061, 4.50, -74.10), 2)) < 0.01
    await bd.cerrar()


async def test_negocios_oculto_y_propiedad_en_actualizar(dsn):
    bd = BaseDatos(dsn, neg.ESQUEMA)
    repo = neg.RepoPostgres(bd)
    f = await repo.crear("luna", dict(NEGOCIO))
    assert await repo.actualizar(f["id"], "intruso", {"visible": False}) is None
    assert (await repo.actualizar(f["id"], "luna", {"visible": False}))["visible"] is False
    assert await repo.buscar(None, None, 5, None, None, None, 20, "ana") == []
    assert [x["id"] for x in await repo.mios("luna")] == [f["id"]]
    await bd.cerrar()


async def test_solicitudes_indice_unico_parcial_y_estados_atomicos(dsn):
    bd = BaseDatos(dsn, sol.ESQUEMA)
    repo = sol.RepoPostgres(bd)
    f = await repo.crear("ana", 1, "peluquería", "Quiero cita", "3001234567")
    with pytest.raises(sol.Duplicada):
        await repo.crear("ana", 1, None, "otra vez", "3001234567")
    assert (await repo.cambiar_estado(f["id"], "CONTACTADA", "llamé"))["estado"] == "CONTACTADA"
    assert (await repo.cambiar_estado(f["id"], "CERRADA", None))["estado"] == "CERRADA"
    with pytest.raises(sol.TransicionInvalida):
        await repo.cambiar_estado(f["id"], "CONTACTADA", None)
    await repo.crear("ana", 1, None, "ya cerrada la anterior: se permite", "3001234567")
    assert len(await repo.de_usuario("ana")) == 2 and len(await repo.de_negocios([1])) == 2
    assert await repo.de_negocios([]) == []
    await bd.cerrar()


async def test_la_sonda_falla_si_la_base_no_esta():
    bd = BaseDatos("postgresql://x:y@127.0.0.1:1/z", "SELECT 1", timeout_s=0.5)
    with pytest.raises(Exception):
        await bd.sonda()
