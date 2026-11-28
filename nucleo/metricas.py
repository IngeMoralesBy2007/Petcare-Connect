"""E3 — Métricas RED (Rate, Errors, Duration) con etiquetas de BAJA cardinalidad.

Etiquetas permitidas: servicio, método, plantilla de ruta (/v1/negocios/{negocio_id}, nunca
la ruta con el id real), clase de estado (2xx, 4xx, 5xx). Jamás: usuario, id, IP, URL completa.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Callable

from fastapi import FastAPI, Request, Response

CUBOS_S = (0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0)


class Registro:
    def __init__(self, servicio: str) -> None:
        self.servicio = servicio
        self.peticiones: dict[tuple[str, str, str], int] = defaultdict(int)
        self.duracion: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * (len(CUBOS_S) + 1))
        self.suma_s: dict[tuple[str, str], float] = defaultdict(float)
        self.medidores: dict[str, Callable[[], dict[str, float]]] = {}

    def observar(self, metodo: str, ruta: str, estado: int, segundos: float) -> None:
        self.peticiones[(metodo, ruta, f"{estado // 100}xx")] += 1
        cubos = self.duracion[(metodo, ruta)]
        for i, tope in enumerate(CUBOS_S):
            if segundos <= tope:
                cubos[i] += 1
                break
        else:
            cubos[-1] += 1
        self.suma_s[(metodo, ruta)] += segundos

    def texto(self) -> str:
        s = self.servicio
        lineas = ["# TYPE pc_peticiones_total counter"]
        for (m, r, c), n in sorted(self.peticiones.items()):
            lineas.append(f'pc_peticiones_total{{servicio="{s}",metodo="{m}",ruta="{r}",clase="{c}"}} {n}')
        lineas.append("# TYPE pc_duracion_segundos histogram")
        for (m, r), cubos in sorted(self.duracion.items()):
            acumulado = 0
            for i, tope in enumerate(CUBOS_S):
                acumulado += cubos[i]
                lineas.append(
                    f'pc_duracion_segundos_bucket{{servicio="{s}",metodo="{m}",ruta="{r}",le="{tope}"}} {acumulado}'
                )
            acumulado += cubos[-1]
            lineas.append(f'pc_duracion_segundos_bucket{{servicio="{s}",metodo="{m}",ruta="{r}",le="+Inf"}} {acumulado}')
            lineas.append(f'pc_duracion_segundos_sum{{servicio="{s}",metodo="{m}",ruta="{r}"}} {self.suma_s[(m, r)]:.6f}')
            lineas.append(f'pc_duracion_segundos_count{{servicio="{s}",metodo="{m}",ruta="{r}"}} {acumulado}')
        for nombre, f in self.medidores.items():
            lineas.append(f"# TYPE {nombre} gauge")
            for etiqueta, valor in f().items():
                lineas.append(f'{nombre}{{servicio="{s}",dependencia="{etiqueta}"}} {valor}')
        return "\n".join(lineas) + "\n"


def instalar_metricas(app: FastAPI, servicio: str) -> Registro:
    reg = Registro(servicio)

    @app.middleware("http")
    async def medir(request: Request, call_next):  # type: ignore[no-untyped-def]
        t0 = time.perf_counter()
        resp = await call_next(request)
        ruta = getattr(request.scope.get("route"), "path", None) or "(sin_ruta)"
        if ruta != "/metrics":
            reg.observar(request.method, ruta, resp.status_code, time.perf_counter() - t0)
        return resp

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(reg.texto(), media_type="text/plain; version=0.0.4")

    return reg
