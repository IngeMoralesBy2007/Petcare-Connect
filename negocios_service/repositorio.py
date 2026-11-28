"""Repositorios del servicio de negocios: PostgreSQL (producción) y memoria (pruebas)."""

from __future__ import annotations

import math
import unicodedata
from typing import Any, Protocol

from nucleo.datos import BaseDatos

ESQUEMA = """
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE TABLE IF NOT EXISTS negocios (
    id          BIGSERIAL PRIMARY KEY,
    dueno       TEXT NOT NULL,
    nombre      TEXT NOT NULL,
    tipo        TEXT NOT NULL CHECK (tipo IN ('VETERINARIA', 'TIENDA', 'AMBOS')),
    descripcion TEXT NOT NULL DEFAULT '',
    direccion   TEXT NOT NULL,
    lat         DOUBLE PRECISION NOT NULL,
    lng         DOUBLE PRECISION NOT NULL,
    servicios   TEXT[] NOT NULL DEFAULT '{}',
    visible     BOOLEAN NOT NULL DEFAULT TRUE,
    busqueda    TSVECTOR NOT NULL,
    creado      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_negocios_geo ON negocios (lat, lng) WHERE visible;
CREATE INDEX IF NOT EXISTS ix_negocios_dueno ON negocios (dueno);
CREATE INDEX IF NOT EXISTS ix_negocios_busqueda ON negocios USING GIN (busqueda);
"""

RADIO_TIERRA_KM = 6371.0088


def distancia_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Fórmula de haversine: distancia sobre la esfera, en kilómetros."""
    f1, f2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((f2 - f1) / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * math.asin(math.sqrt(a))


def _normalizar(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _texto_busqueda(n: dict[str, Any]) -> str:
    return _normalizar(" ".join([n["nombre"], n["descripcion"], *n["servicios"]]))


class Repositorio(Protocol):
    async def buscar(self, lat: float | None, lng: float | None, radio_km: float, q: str | None,
                     servicio: str | None, tipo: str | None, limite: int, yo: str) -> list[dict]: ...
    async def obtener(self, negocio_id: int) -> dict | None: ...
    async def mios(self, dueno: str) -> list[dict]: ...
    async def crear(self, dueno: str, datos: dict) -> dict: ...
    async def actualizar(self, negocio_id: int, dueno: str, cambios: dict) -> dict | None: ...
    async def contar(self) -> int: ...
    async def sonda(self) -> bool: ...


class RepoMemoria:
    """Mismo contrato que PostgreSQL, sin red: para pruebas unitarias."""

    def __init__(self) -> None:
        self.filas: dict[int, dict] = {}
        self._sig = 1
        self.caida = False  # simula «la base propia está apagada»

    def _vivo(self) -> None:
        if self.caida:
            raise ConnectionError("base apagada")

    async def sonda(self) -> bool:
        self._vivo()
        return True

    async def contar(self) -> int:
        self._vivo()
        return len(self.filas)

    async def crear(self, dueno: str, datos: dict) -> dict:
        self._vivo()
        fila = {**datos, "id": self._sig, "dueno": dueno, "visible": True}
        self.filas[self._sig] = fila
        self._sig += 1
        return dict(fila)

    async def obtener(self, negocio_id: int) -> dict | None:
        self._vivo()
        f = self.filas.get(negocio_id)
        return dict(f) if f else None

    async def mios(self, dueno: str) -> list[dict]:
        self._vivo()
        return [dict(f) for f in self.filas.values() if f["dueno"] == dueno]

    async def actualizar(self, negocio_id: int, dueno: str, cambios: dict) -> dict | None:
        self._vivo()
        f = self.filas.get(negocio_id)
        if f is None or f["dueno"] != dueno:
            return None
        f.update({k: v for k, v in cambios.items() if v is not None})
        return dict(f)

    async def buscar(self, lat, lng, radio_km, q, servicio, tipo, limite, yo):  # type: ignore[no-untyped-def]
        self._vivo()
        salida = []
        for f in self.filas.values():
            if not f["visible"]:
                continue
            if tipo and f["tipo"] not in (tipo, "AMBOS"):
                continue
            if servicio and _normalizar(servicio) not in [_normalizar(s) for s in f["servicios"]]:
                continue
            if q and not all(t.rstrip("s") in _texto_busqueda(f) for t in _normalizar(q).split()):
                continue
            fila = dict(f)
            if lat is not None and lng is not None:
                d = distancia_km(lat, lng, f["lat"], f["lng"])
                if d > radio_km:
                    continue
                fila["distancia_km"] = round(d, 2)
            salida.append(fila)
        salida.sort(key=lambda r: (r.get("distancia_km", 0), r["nombre"]))
        return salida[:limite]


class RepoPostgres:
    def __init__(self, bd: BaseDatos) -> None:
        self.bd = bd

    async def sonda(self) -> bool:
        return await self.bd.sonda()

    async def contar(self) -> int:
        pool = await self.bd.pool()
        return await pool.fetchval("SELECT count(*) FROM negocios")

    @staticmethod
    def _fila(r: Any) -> dict:
        d = dict(r)
        d["servicios"] = list(d["servicios"])
        return d

    async def crear(self, dueno: str, datos: dict) -> dict:
        pool = await self.bd.pool()
        texto = " ".join([datos["nombre"], datos.get("descripcion", ""), *datos["servicios"]])
        r = await pool.fetchrow(
            """INSERT INTO negocios (dueno, nombre, tipo, descripcion, direccion, lat, lng, servicios, busqueda)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8, to_tsvector('spanish', unaccent($9)))
               RETURNING id, dueno, nombre, tipo, descripcion, direccion, lat, lng, servicios, visible""",
            dueno, datos["nombre"], datos["tipo"], datos.get("descripcion", ""), datos["direccion"],
            datos["lat"], datos["lng"], datos["servicios"], texto,
        )
        return self._fila(r)

    async def obtener(self, negocio_id: int) -> dict | None:
        pool = await self.bd.pool()
        r = await pool.fetchrow(
            "SELECT id, dueno, nombre, tipo, descripcion, direccion, lat, lng, servicios, visible FROM negocios WHERE id=$1",
            negocio_id,
        )
        return self._fila(r) if r else None

    async def mios(self, dueno: str) -> list[dict]:
        pool = await self.bd.pool()
        rs = await pool.fetch(
            "SELECT id, dueno, nombre, tipo, descripcion, direccion, lat, lng, servicios, visible FROM negocios WHERE dueno=$1 ORDER BY id",
            dueno,
        )
        return [self._fila(r) for r in rs]

    async def actualizar(self, negocio_id: int, dueno: str, cambios: dict) -> dict | None:
        actual = await self.obtener(negocio_id)
        if actual is None or actual["dueno"] != dueno:
            return None
        nuevo = {**actual, **{k: v for k, v in cambios.items() if v is not None}}
        texto = " ".join([nuevo["nombre"], nuevo["descripcion"], *nuevo["servicios"]])
        pool = await self.bd.pool()
        r = await pool.fetchrow(
            """UPDATE negocios SET descripcion=$3, servicios=$4, visible=$5, busqueda=to_tsvector('spanish', unaccent($6))
               WHERE id=$1 AND dueno=$2
               RETURNING id, dueno, nombre, tipo, descripcion, direccion, lat, lng, servicios, visible""",
            negocio_id, dueno, nuevo["descripcion"], nuevo["servicios"], nuevo["visible"], texto,
        )
        return self._fila(r) if r else None

    async def buscar(self, lat, lng, radio_km, q, servicio, tipo, limite, yo):  # type: ignore[no-untyped-def]
        """Filtro grueso en SQL (caja geográfica + índices) y distancia exacta por haversine."""
        cond, args = ["visible"], []

        def p(valor: Any) -> str:
            args.append(valor)
            return f"${len(args)}"

        if tipo:
            cond.append(f"tipo IN ({p(tipo)}, 'AMBOS')")
        if servicio:
            cond.append(f"servicios @> ARRAY[{p(_normalizar(servicio))}]::text[]")
        if q:
            cond.append(f"busqueda @@ plainto_tsquery('spanish', unaccent({p(q)}))")
        dist = "NULL::double precision"
        if lat is not None and lng is not None:
            dlat = radio_km / 111.0
            dlng = radio_km / (111.0 * max(math.cos(math.radians(lat)), 0.01))
            cond.append(f"lat BETWEEN {p(lat - dlat)} AND {p(lat + dlat)}")
            cond.append(f"lng BETWEEN {p(lng - dlng)} AND {p(lng + dlng)}")
            la, ln = p(lat), p(lng)
            dist = (f"({RADIO_TIERRA_KM} * 2 * asin(sqrt(power(sin(radians(lat - {la}) / 2), 2) + "
                    f"cos(radians({la})) * cos(radians(lat)) * power(sin(radians(lng - {ln}) / 2), 2))))")
        sql = (f"SELECT * FROM (SELECT id, dueno, nombre, tipo, descripcion, direccion, lat, lng, servicios, visible, "
               f"{dist} AS distancia_km FROM negocios WHERE {' AND '.join(cond)}) t ")
        if lat is not None and lng is not None:
            sql += f"WHERE distancia_km <= {p(radio_km)} "
        sql += f"ORDER BY distancia_km NULLS LAST, nombre LIMIT {p(limite)}"
        pool = await self.bd.pool()
        rs = await pool.fetch(sql, *args)
        salida = []
        for r in rs:
            d = self._fila(r)
            if d["distancia_km"] is not None:
                d["distancia_km"] = round(d["distancia_km"], 2)
            salida.append(d)
        return salida
