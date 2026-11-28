"""D1–D4 — Un cliente por dependencia, retry con jitter, circuit breaker y fallback.

Orden de composición (de afuera hacia adentro):   breaker( retry( llamada ) )
  * El breaker ve el resultado FINAL de cada operación (ya con sus reintentos).
  * El retry vive en UNA sola capa de la cadena (el BFF); los core no reintentan,
    para que un fallo no se multiplique (2 intentos × 2 intentos × ... = tormenta).
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

log = logging.getLogger("resiliencia")

ESTADOS_TRANSITORIOS_HTTP = frozenset({502, 503, 504})


def cliente_http(
    base_url: str,
    conexion_ms: int,
    lectura_ms: int,
    max_conexiones: int = 20,
    transporte: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """D1 — Un cliente (= un pool = un mamparo) POR dependencia; nunca timeout=None.

    Los timeouts salen del presupuesto de tiempo (config), no de la intuición.
    `transporte` solo lo usan las pruebas para enchufar una app ASGI.
    """
    return httpx.AsyncClient(
        base_url=base_url,
        transport=transporte,
        timeout=httpx.Timeout(
            connect=conexion_ms / 1000,
            read=lectura_ms / 1000,
            write=1.0,
            pool=0.2,
        ),
        limits=httpx.Limits(
            max_connections=max_conexiones,
            max_keepalive_connections=max_conexiones,
        ),
    )


def es_transitorio(exc: BaseException) -> bool:
    """D2 — Solo se reintenta lo que puede arreglarse solo: red caída, timeout, 502/503/504.

    Un 400/401/403/404/409/422 es un error del llamador: reintentar no lo cambia.
    """
    if isinstance(exc, httpx.TransportError):  # Timeout*, ConnectError, ReadError, PoolTimeout...
        return True
    return (
        isinstance(exc, httpx.HTTPStatusError)
        and exc.response.status_code in ESTADOS_TRANSITORIOS_HTTP
    )


def culpa_del_llamador(exc: BaseException) -> bool:
    """D3 — Un 4xx no es un fallo de la dependencia: no cuenta para abrir el breaker."""
    return (
        isinstance(exc, httpx.HTTPStatusError)
        and 400 <= exc.response.status_code < 500
    )


async def con_reintento(
    llamada: Callable[[], Awaitable[Any]],
    intentos: int = 2,
    base_s: float = 0.1,
    tope_s: float = 0.4,
    dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Any:
    """Backoff exponencial con jitter completo: espera ~ U(0, min(tope, base·2^n))."""
    for n in range(intentos):
        try:
            return await llamada()
        except Exception as exc:
            if not es_transitorio(exc) or n == intentos - 1:
                raise
            await dormir(random.uniform(0, min(tope_s, base_s * 2**n)))
    raise AssertionError("inalcanzable")  # pragma: no cover


class CircuitoAbierto(RuntimeError):
    """El breaker de la dependencia está OPEN: se falla rápido, sin llamarla."""


class Breaker:
    """CLOSED → OPEN → HALF_OPEN → CLOSED, con ventana deslizante y muestra mínima."""

    CODIGO = {"CLOSED": 0, "HALF_OPEN": 1, "OPEN": 2}

    def __init__(
        self,
        nombre: str,
        umbral: float = 0.5,
        minimo: int = 10,
        ventana_s: float = 30.0,
        reposo_s: float = 15.0,
        pruebas: int = 2,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self.nombre = nombre
        self.umbral, self.minimo = umbral, minimo
        self.ventana_s, self.reposo_s, self.pruebas = ventana_s, reposo_s, pruebas
        self._estado = "CLOSED"
        self._eventos: deque[tuple[float, bool]] = deque()  # (instante, fue_ok)
        self._abierto_desde = 0.0
        self._ok_en_prueba = 0
        self._reloj = reloj

    @property
    def estado(self) -> str:
        return self._estado

    def _cambiar(self, nuevo: str) -> None:
        if nuevo != self._estado:
            log.warning("breaker %s: %s -> %s", self.nombre, self._estado, nuevo)
            self._estado = nuevo

    def _tasa_de_fallos(self) -> tuple[int, float]:
        corte = self._reloj() - self.ventana_s
        while self._eventos and self._eventos[0][0] < corte:
            self._eventos.popleft()
        n = len(self._eventos)
        fallos = sum(1 for _, ok in self._eventos if not ok)
        return n, (fallos / n if n else 0.0)

    def _registrar(self, ok: bool) -> None:
        self._eventos.append((self._reloj(), ok))
        if ok:
            if self._estado == "HALF_OPEN":
                self._ok_en_prueba += 1
                if self._ok_en_prueba >= self.pruebas:
                    self._cambiar("CLOSED")
                    self._ok_en_prueba = 0
                    self._eventos.clear()
            return
        n, tasa = self._tasa_de_fallos()
        if self._estado == "HALF_OPEN" or (n >= self.minimo and tasa >= self.umbral):
            self._cambiar("OPEN")
            self._abierto_desde = self._reloj()
            self._ok_en_prueba = 0

    async def llamar(self, f: Callable[[], Awaitable[Any]]) -> Any:
        if self._estado == "OPEN":
            if self._reloj() - self._abierto_desde < self.reposo_s:
                raise CircuitoAbierto(self.nombre)
            self._cambiar("HALF_OPEN")
            self._ok_en_prueba = 0
        try:
            resultado = await f()
        except Exception as exc:
            # Un 4xx es culpa del llamador: cuenta como éxito de la dependencia.
            self._registrar(culpa_del_llamador(exc))
            raise
        self._registrar(True)
        return resultado


def breaker_desde(cfg: Any, nombre: str) -> Breaker:
    """Crea un breaker con los umbrales de la configuración (nada escrito en el código)."""
    return Breaker(
        nombre,
        umbral=cfg.breaker_umbral,
        minimo=cfg.breaker_minimo,
        ventana_s=cfg.breaker_ventana_s,
        reposo_s=cfg.breaker_reposo_s,
        pruebas=cfg.breaker_pruebas,
    )


async def con_fallback(
    llamada: Callable[[], Awaitable[Any]],
    fallback: Callable[[Exception], Any],
) -> Any:
    """D4 — Degradación honesta: el fallback declara que falta algo; NUNCA inventa datos."""
    try:
        return await llamada()
    except (CircuitoAbierto, httpx.HTTPError) as exc:
        return fallback(exc)
