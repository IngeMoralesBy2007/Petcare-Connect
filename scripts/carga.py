"""Generador de carga y medidor para el experimento de caos (sin dependencias nuevas: httpx).

Uso:  python scripts/carga.py --base http://localhost --ruta /v1/inicio --rps 10 --segundos 30 \
          --usuario ana --clave CAMBIEME-ana [--metodo GET] [--salida resultado.json]

Imprime un resumen (códigos, degradados, p50/p95/p99) y una línea por segundo, para ver CUÁNDO cambia
el comportamiento al inyectar la falla.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter, defaultdict

import httpx


def percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    v = sorted(valores)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))]


async def main(a: argparse.Namespace) -> dict:
    async with httpx.AsyncClient(base_url=a.base, timeout=5.0) as c:
        t = (await c.post("/auth/token", json={"usuario": a.usuario, "clave": a.clave})).json()["access_token"]
        cab = {"Authorization": f"Bearer {t}"}
        por_segundo: dict[int, Counter] = defaultdict(Counter)
        latencias: list[float] = []
        codigos: Counter = Counter()
        degradadas = 0
        inicio = time.monotonic()

        async def una() -> None:
            nonlocal degradadas
            t0 = time.monotonic()
            try:
                r = await c.request(a.metodo, a.ruta, headers=cab)
                codigo = r.status_code
                if r.headers.get("x-degradado"):
                    degradadas += 1
            except httpx.HTTPError as exc:
                codigo = type(exc).__name__
            dt = time.monotonic() - t0
            latencias.append(dt)
            codigos[codigo] += 1
            por_segundo[int(t0 - inicio)][str(codigo)] += 1

        tareas = []
        for i in range(a.rps * a.segundos):
            tareas.append(asyncio.create_task(una()))
            await asyncio.sleep(1 / a.rps)
        await asyncio.gather(*tareas)
    resumen = {
        "ruta": a.ruta, "rps": a.rps, "segundos": a.segundos, "total": len(latencias),
        "codigos": {str(k): v for k, v in sorted(codigos.items(), key=lambda kv: str(kv[0]))},
        "degradadas": degradadas,
        "p50_ms": round(percentil(latencias, 50) * 1000), "p95_ms": round(percentil(latencias, 95) * 1000),
        "p99_ms": round(percentil(latencias, 99) * 1000), "max_ms": round(max(latencias) * 1000),
        "por_segundo": {str(k): dict(v) for k, v in sorted(por_segundo.items())},
    }
    return resumen


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost")
    ap.add_argument("--ruta", default="/v1/inicio")
    ap.add_argument("--metodo", default="GET")
    ap.add_argument("--rps", type=int, default=10)
    ap.add_argument("--segundos", type=int, default=30)
    ap.add_argument("--usuario", default="ana")
    ap.add_argument("--clave", default="CAMBIEME-ana")
    ap.add_argument("--salida")
    r = asyncio.run(main(ap.parse_args()))
    por = r.pop("por_segundo")
    print(json.dumps(r, ensure_ascii=False))
    for s, c in por.items():
        print(f"t={s:>3}s  {c}")
    if ap.parse_args().salida:
        json.dump({**r, "por_segundo": por}, open(ap.parse_args().salida, "w"), ensure_ascii=False, indent=1)
