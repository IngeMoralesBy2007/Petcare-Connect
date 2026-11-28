"""Repositorios del servicio de solicitudes: PostgreSQL y memoria."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Protocol

from nucleo.datos import BaseDatos

ESQUEMA = """
CREATE TABLE IF NOT EXISTS solicitudes (
    id          BIGSERIAL PRIMARY KEY,
    usuario     TEXT NOT NULL,
    negocio_id  BIGINT NOT NULL,
    servicio    TEXT,
    mensaje     TEXT NOT NULL,
    telefono    TEXT NOT NULL,
    estado      TEXT NOT NULL DEFAULT 'ENVIADA' CHECK (estado IN ('ENVIADA', 'CONTACTADA', 'CERRADA')),
    nota_negocio TEXT,
    creada      TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizada TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Una sola solicitud ENVIADA por usuario y negocio (anti-spam, RNF de privacidad/abuso).
CREATE UNIQUE INDEX IF NOT EXISTS ux_solicitud_enviada ON solicitudes (usuario, negocio_id) WHERE estado = 'ENVIADA';
CREATE INDEX IF NOT EXISTS ix_solicitudes_usuario ON solicitudes (usuario, creada DESC);
CREATE INDEX IF NOT EXISTS ix_solicitudes_negocio ON solicitudes (negocio_id, estado);
"""

# Máquina de estados: de qué estados se puede llegar a cada uno.
DESDE = {"CONTACTADA": ("ENVIADA",), "CERRADA": ("ENVIADA", "CONTACTADA")}

COLUMNAS = "id, usuario, negocio_id, servicio, mensaje, telefono, estado, nota_negocio, creada, actualizada"


class Duplicada(Exception):
    """Ya existe una solicitud ENVIADA de este usuario a este negocio."""


class TransicionInvalida(Exception):
    """El estado actual no permite pasar al pedido."""


def telefono_valido(t: str) -> bool:
    return re.fullmatch(r"\+?\d{7,15}", re.sub(r"[\s-]", "", t)) is not None


class Repositorio(Protocol):
    async def crear(self, usuario: str, negocio_id: int, servicio: str | None, mensaje: str, telefono: str) -> dict: ...
    async def obtener(self, solicitud_id: int) -> dict | None: ...
    async def de_usuario(self, usuario: str) -> list[dict]: ...
    async def de_negocios(self, negocio_ids: list[int]) -> list[dict]: ...
    async def cambiar_estado(self, solicitud_id: int, nuevo: str, nota: str | None) -> dict: ...
    async def sonda(self) -> bool: ...


class RepoMemoria:
    def __init__(self) -> None:
        self.filas: dict[int, dict] = {}
        self._sig = 1
        self.caida = False

    def _vivo(self) -> None:
        if self.caida:
            raise ConnectionError("base apagada")

    async def sonda(self) -> bool:
        self._vivo()
        return True

    async def crear(self, usuario, negocio_id, servicio, mensaje, telefono):  # type: ignore[no-untyped-def]
        self._vivo()
        if any(f["usuario"] == usuario and f["negocio_id"] == negocio_id and f["estado"] == "ENVIADA"
               for f in self.filas.values()):
            raise Duplicada()
        ahora = datetime.now(timezone.utc)
        f = dict(id=self._sig, usuario=usuario, negocio_id=negocio_id, servicio=servicio, mensaje=mensaje,
                 telefono=telefono, estado="ENVIADA", nota_negocio=None, creada=ahora, actualizada=ahora)
        self.filas[self._sig] = f
        self._sig += 1
        return dict(f)

    async def obtener(self, solicitud_id: int) -> dict | None:
        self._vivo()
        f = self.filas.get(solicitud_id)
        return dict(f) if f else None

    async def de_usuario(self, usuario: str) -> list[dict]:
        self._vivo()
        return sorted((dict(f) for f in self.filas.values() if f["usuario"] == usuario), key=lambda f: -f["id"])

    async def de_negocios(self, negocio_ids: list[int]) -> list[dict]:
        self._vivo()
        return sorted((dict(f) for f in self.filas.values() if f["negocio_id"] in negocio_ids), key=lambda f: -f["id"])

    async def cambiar_estado(self, solicitud_id, nuevo, nota):  # type: ignore[no-untyped-def]
        self._vivo()
        f = self.filas[solicitud_id]
        if f["estado"] not in DESDE[nuevo]:
            raise TransicionInvalida(f["estado"])
        f.update(estado=nuevo, nota_negocio=nota, actualizada=datetime.now(timezone.utc))
        return dict(f)


class RepoPostgres:
    def __init__(self, bd: BaseDatos) -> None:
        self.bd = bd

    async def sonda(self) -> bool:
        return await self.bd.sonda()

    async def crear(self, usuario, negocio_id, servicio, mensaje, telefono):  # type: ignore[no-untyped-def]
        import asyncpg

        pool = await self.bd.pool()
        try:
            r = await pool.fetchrow(
                f"""INSERT INTO solicitudes (usuario, negocio_id, servicio, mensaje, telefono)
                    VALUES ($1,$2,$3,$4,$5) RETURNING {COLUMNAS}""",
                usuario, negocio_id, servicio, mensaje, telefono,
            )
        except asyncpg.UniqueViolationError as exc:
            raise Duplicada() from exc
        return dict(r)

    async def obtener(self, solicitud_id: int) -> dict | None:
        pool = await self.bd.pool()
        r = await pool.fetchrow(f"SELECT {COLUMNAS} FROM solicitudes WHERE id=$1", solicitud_id)
        return dict(r) if r else None

    async def de_usuario(self, usuario: str) -> list[dict]:
        pool = await self.bd.pool()
        return [dict(r) for r in await pool.fetch(
            f"SELECT {COLUMNAS} FROM solicitudes WHERE usuario=$1 ORDER BY id DESC LIMIT 100", usuario)]

    async def de_negocios(self, negocio_ids: list[int]) -> list[dict]:
        if not negocio_ids:
            return []
        pool = await self.bd.pool()
        return [dict(r) for r in await pool.fetch(
            f"SELECT {COLUMNAS} FROM solicitudes WHERE negocio_id = ANY($1::bigint[]) ORDER BY id DESC LIMIT 200",
            negocio_ids)]

    async def cambiar_estado(self, solicitud_id, nuevo, nota):  # type: ignore[no-untyped-def]
        pool = await self.bd.pool()
        # Transición atómica: solo cambia si el estado actual lo permite.
        r: Any = await pool.fetchrow(
            f"""UPDATE solicitudes SET estado=$2, nota_negocio=$3, actualizada=now()
                WHERE id=$1 AND estado = ANY($4::text[]) RETURNING {COLUMNAS}""",
            solicitud_id, nuevo, nota, list(DESDE[nuevo]),
        )
        if r is None:
            raise TransicionInvalida()
        return dict(r)
