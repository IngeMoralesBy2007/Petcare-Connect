"""Acceso a PostgreSQL: un pool por servicio, esquema propio y tolerancia a base dormida (Neon)."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# Errores que significan «mi base no responde»: se traducen a 503 (no a 500).
ERRORES_DE_BASE = (
    asyncpg.PostgresConnectionError,
    asyncpg.ConnectionDoesNotExistError,
    asyncpg.InterfaceError,
    OSError,
    asyncio.TimeoutError,
    ConnectionError,
)


def normalizar_dsn_asyncpg(dsn: str) -> tuple[str, dict[str, Any]]:
    """Adapta cadenas de Neon/Render (?sslmode=require&channel_binding=require) a asyncpg.

    asyncpg no acepta `channel_binding` ni `sslmode` en la query: se traducen a `ssl=True`.
    """
    partes = urlsplit(dsn)
    if not partes.scheme.startswith("postgres"):
        return dsn, {}
    params = dict(parse_qsl(partes.query, keep_blank_values=True))
    sslmode = params.pop("sslmode", None)
    params.pop("channel_binding", None)
    conectar: dict[str, Any] = {}
    if sslmode in ("require", "verify-ca", "verify-full"):
        conectar["ssl"] = True
    esquema = "postgresql" if "+" in partes.scheme else partes.scheme
    limpia = urlunsplit((esquema, partes.netloc, partes.path, urlencode(params), partes.fragment))
    return limpia, conectar


class BaseDatos:
    """Pool perezoso y tolerante a bases gratuitas que se suspenden (Neon)."""

    def __init__(
        self,
        dsn: str,
        esquema_sql: str,
        timeout_s: float = 30.0,
        max_inactividad_s: float = 240.0,
    ) -> None:
        self._dsn_limpio, self._conectar_extra = normalizar_dsn_asyncpg(dsn)
        self._esquema = esquema_sql
        self._timeout = timeout_s
        self._max_inactividad = max_inactividad_s
        self._pool: asyncpg.Pool | None = None
        self._candado = asyncio.Lock()

    async def pool(self) -> asyncpg.Pool:
        async with self._candado:
            if self._pool is None:
                pool = await asyncpg.create_pool(
                    self._dsn_limpio,
                    min_size=1,
                    max_size=5,
                    timeout=self._timeout,
                    command_timeout=max(self._timeout, 3.0),
                    max_inactive_connection_lifetime=self._max_inactividad,
                    **self._conectar_extra,
                )
                async with pool.acquire(timeout=self._timeout) as con:
                    await con.execute(self._esquema)
                self._pool = pool
        return self._pool

    async def reiniciar_si_roto(self) -> None:
        """Descarta un pool cuyas conexiones cerró Neon por inactividad."""
        async with self._candado:
            if self._pool is not None:
                try:
                    await asyncio.wait_for(self._pool.close(), timeout=2.0)
                except Exception:  # noqa: BLE001
                    self._pool.terminate()
                self._pool = None

    async def sonda(self) -> bool:
        """B2/B4 — SELECT 1 contra la base PROPIA (pre-ping real sobre la conexión)."""
        try:
            pool = await self.pool()
            async with pool.acquire(timeout=self._timeout) as con:
                return await asyncio.wait_for(con.fetchval("SELECT 1"), self._timeout) == 1
        except ERRORES_DE_BASE:
            await self.reiniciar_si_roto()
            raise

    async def cerrar(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None


def manejar_base_caida(app: FastAPI) -> None:
    """Si la base cae, la respuesta es un 503 honesto, no un 500 con traza."""

    async def _handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=503, content={"error": "base de datos no disponible"})

    for clase in ERRORES_DE_BASE:
        app.add_exception_handler(clase, _handler)
