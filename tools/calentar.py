"""Despierta los servicios gratuitos en Render antes de la sustentación.

Uso:
  python tools/calentar.py https://pc-negocios.onrender.com https://pc-solicitudes.onrender.com https://pc-bff.onrender.com

Los servicios del plan gratuito se duermen tras 15 min sin tráfico y tardan ~1 min en despertar.
No ejecutar en bucle continuo: agotaría las 750 horas mensuales del espacio de trabajo.
"""

import sys
import time

import httpx


def main(urls: list[str]) -> int:
    if not urls:
        print("Uso: python tools/calentar.py <URL_1> [URL_2 ...]")
        return 1
    fallos = 0
    for url in urls:
        inicio = time.time()
        listo = False
        for _ in range(15):
            try:
                r = httpx.get(url.rstrip("/") + "/health/ready", timeout=30)
                print(f"{url}: {r.status_code} en {time.time() - inicio:.0f} s")
                if r.status_code == 200:
                    listo = True
                    break
            except httpx.HTTPError as exc:
                print(f"{url}: esperando ({type(exc).__name__})")
            time.sleep(5)
        if not listo:
            fallos += 1
    return 1 if fallos else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
