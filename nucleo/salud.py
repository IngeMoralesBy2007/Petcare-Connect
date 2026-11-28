"""B2 — Tres sondas distintas. Cada una responde una pregunta diferente.

  /health/live     ¿el proceso está vivo?              -> nunca consulta nada externo.
  /health/startup  ¿ya terminó de arrancar?            -> 503 hasta que lifespan lo marca.
  /health/ready    ¿puede recibir tráfico ahora mismo? -> SOLO recursos PROPIOS (su base).

La readiness jamás consulta a otros servicios ni a proveedores externos: eso convertiría
la degradación de un vecino en la caída de todos (fallo en cascada).
"""

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Response, status

Sonda = Callable[[], Awaitable[bool]]


class Salud:
    def __init__(self, dependencias_propias: dict[str, Sonda] | None = None) -> None:
        self.dependencias_propias = dependencias_propias or {}
        self.arrancado = False
        self.router = self._construir()

    def _construir(self) -> APIRouter:
        r = APIRouter(tags=["operacion"])

        @r.get("/health/live")
        async def live() -> dict[str, str]:
            return {"status": "alive"}

        @r.get("/health/startup")
        async def startup(resp: Response) -> dict[str, str]:
            if not self.arrancado:
                resp.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
                return {"status": "starting"}
            return {"status": "started"}

        @r.get("/health/ready")
        async def ready(resp: Response) -> dict[str, object]:
            detalle: dict[str, bool] = {}
            for nombre, sonda in self.dependencias_propias.items():
                try:
                    detalle[nombre] = bool(await sonda())
                except Exception:  # noqa: BLE001 - una sonda que falla = recurso caído
                    detalle[nombre] = False
            if not all(detalle.values()):
                resp.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
                return {"status": "not_ready", "dependencias": detalle}
            return {"status": "ready", "dependencias": detalle}

        return r
