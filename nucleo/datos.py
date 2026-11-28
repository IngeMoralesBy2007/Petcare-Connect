"""Acceso a PostgreSQL: un pool por servicio, esquema propio y sonda de readiness real."""

from __future__ import annotations

import asyncio

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# Errores que significan «mi base no responde»: se traducen a 503 (no a 500).
ERRORES_DE_BASE = (
    asyncpg.PostgresConnectionError,
    asyncpg.InterfaceError,
    OSError,
    asyncio.TimeoutError,
    ConnectionError,
)


class BaseDatos:
    """Pool perezoso: el servicio arranca aunque la base tarde; la readiness lo refleja."""

    def __init__(self, dsn: str, esquema_sql: str, timeout_s: float = 1.0) -> None:
        self._dsn, self._esquema, self._timeout = dsn, esquema_sql, timeout_s
        self._pool: asyncpg.Pool | None = None
        self._candado = asyncio.Lock()

    async def pool(self) -> asyncpg.Pool:
        async with self._candado:
            if self._pool is None:
                pool = await asyncpg.create_pool(
                    self._dsn,
                    min_size=1,
                    max_size=5,
                    timeout=self._timeout,
                    command_timeout=self._timeout * 3,
                )
                async with pool.acquire(timeout=self._timeout) as con:
                    await con.execute(self._esquema)
                self._pool = pool
        return self._pool

    async def sonda(self) -> bool:
        """B2 — SELECT 1 contra la base PROPIA. Si no responde, el servicio no está listo."""
        pool = await self.pool()
        async with pool.acquire(timeout=self._timeout) as con:
            return await asyncio.wait_for(con.fetchval("SELECT 1"), self._timeout) == 1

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
