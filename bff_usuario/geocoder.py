"""Geocodificación de zonas/direcciones con HERE API u OpenStreetMap Nominatim + fallback local.

El proveedor externo se configura por entorno (`PC_GEOCODER_URL` y opcionalmente `PC_HERE_API_KEY`).
Si el proveedor no está configurado o falla, `con_fallback` resuelve zonas conocidas sin caer.
"""

from __future__ import annotations

import unicodedata
from typing import Any

import httpx

from nucleo.resiliencia import Breaker, con_fallback

ZONAS_CONOCIDAS: dict[str, tuple[float, float, str]] = {
    "chapinero": (4.6486, -74.0628, "Chapinero, Bogotá"),
    "usaquen": (4.6967, -74.0308, "Usaquén, Bogotá"),
    "parque 93": (4.6767, -74.0483, "Parque de la 93, Bogotá"),
    "suba": (4.7410, -74.0840, "Suba, Bogotá"),
    "cedritos": (4.7235, -74.0410, "Cedritos, Bogotá"),
    "teusaquillo": (4.6392, -74.0736, "Teusaquillo, Bogotá"),
    "salitre": (4.6580, -74.1095, "Ciudad Salitre, Bogotá"),
    "centro": (4.5981, -74.0758, "Centro Histórico, Bogotá"),
    "bogota": (4.6533, -74.0620, "Bogotá, Colombia"),
}


def _normalizar(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto.lower().strip())
        if unicodedata.category(c) != "Mn"
    )


def _fallback_zona(q: str, motivo: str) -> dict[str, Any]:
    norm = _normalizar(q)
    for clave, (lat, lng, etiqueta) in ZONAS_CONOCIDAS.items():
        if clave in norm or norm in clave:
            return {
                "lat": lat,
                "lng": lng,
                "etiqueta": etiqueta,
                "fuente": "fallback_local",
                "degradado": True,
                "motivo": motivo,
            }
    lat, lng, etiqueta = ZONAS_CONOCIDAS["bogota"]
    return {
        "lat": lat,
        "lng": lng,
        "etiqueta": f"{q.strip()} (aprox. {etiqueta})",
        "fuente": "fallback_local",
        "degradado": True,
        "motivo": motivo,
    }


def _parsear_respuesta_externa(datos: Any, es_here: bool, q: str) -> dict[str, Any] | None:
    if es_here and isinstance(datos, dict):
        items = datos.get("items") or []
        if items:
            pos = items[0].get("position") or {}
            if "lat" in pos and "lng" in pos:
                return {
                    "lat": float(pos["lat"]),
                    "lng": float(pos["lng"]),
                    "etiqueta": items[0].get("title") or q,
                    "fuente": "here_api",
                    "degradado": False,
                }
    if not es_here and isinstance(datos, list) and datos:
        item = datos[0]
        if "lat" in item and "lon" in item:
            return {
                "lat": float(item["lat"]),
                "lng": float(item["lon"]),
                "etiqueta": item.get("display_name") or q,
                "fuente": "nominatim_osm",
                "degradado": False,
            }
    return None


async def geocodificar(
    cli: httpx.AsyncClient | None,
    br: Breaker,
    url_base: str,
    here_api_key: str,
    q: str,
) -> dict[str, Any]:
    """Busca coordenadas para `q` usando HERE API (si hay key) o Nominatim, con breaker y fallback."""
    if cli is None or not url_base.strip():
        return _fallback_zona(q, "sin_proveedor_configurado")

    es_here = bool(here_api_key.strip()) or "hereapi.com" in url_base.lower()

    async def consultar() -> dict[str, Any]:
        if es_here:
            params = {"q": q, "limit": 1, "apiKey": here_api_key.strip()}
            headers = {"Accept": "application/json"}
        else:
            params = {"q": q, "format": "json", "limit": 1}
            headers = {"Accept": "application/json", "User-Agent": "PetCareConnect/2.0"}
        r = await cli.get(url_base, params=params, headers=headers)
        r.raise_for_status()
        encontrado = _parsear_respuesta_externa(r.json(), es_here, q)
        if encontrado is None:
            return _fallback_zona(q, "sin_resultados")
        return encontrado

    return await con_fallback(
        lambda: br.llamar(consultar),
        lambda exc: _fallback_zona(q, type(exc).__name__),
    )
