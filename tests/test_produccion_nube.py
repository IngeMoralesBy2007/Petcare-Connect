"""A3/B1/B4/C1/C2/C3/D1 — Pruebas específicas del despliegue en la nube (Neon + Render + Web UI)."""
import pathlib
import re

import httpx
from cryptography.hazmat.primitives import serialization

from nucleo.config import AjustesComunes, cargar
from nucleo.datos import normalizar_dsn_asyncpg
from nucleo.presupuesto import espera_total_maxima_ms, peor_caso_ms
from nucleo.seguridad import fijar_proveedor_clave
from tests.helpers import CLAVE, NEGOCIO, SCOPES_NEGOCIO, Sistema, asgi, h, token

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def test_normalizar_dsn_neon_traduce_sslmode_y_elimina_channel_binding():
    dsn = "postgresql://usr:pwd@ep-cool-123.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    limpia, extra = normalizar_dsn_asyncpg(dsn)
    assert "sslmode" not in limpia and "channel_binding" not in limpia
    assert limpia.startswith("postgresql://usr:pwd@ep-cool-123.us-east-2.aws.neon.tech/neondb")
    assert extra == {"ssl": True}


def test_config_exige_jwks_o_public_key(monkeypatch):
    from pydantic import ValidationError

    monkeypatch.setenv("PC_JWT_JWKS_URL", "")
    monkeypatch.setenv("PC_JWT_PUBLIC_KEY", "")
    try:
        AjustesComunes(_env_file=None)
    except ValidationError as exc:
        assert "PC_JWT_JWKS_URL" in str(exc) or "PC_JWT_PUBLIC_KEY" in str(exc)
    else:
        raise AssertionError("Debió exigir JWKS o clave pública PEM")


async def test_validacion_jwt_con_clave_publica_pem_sin_jwks(monkeypatch):
    pem = CLAVE.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("utf-8").strip().replace("\n", "\\n")
    monkeypatch.setenv("PC_JWT_JWKS_URL", "")
    monkeypatch.setenv("PC_JWT_PUBLIC_KEY", pem)
    cargar.cache_clear()
    fijar_proveedor_clave(None)
    try:
        s = Sistema()
        async with asgi(s.negocios) as c:
            ok = await c.get("/v1/negocios", headers=h(token()))
            mal = await c.get("/v1/negocios", headers=h(token(exp_en=-300)))
            assert ok.status_code == 200
            assert mal.status_code == 401
    finally:
        fijar_proveedor_clave(lambda kid: CLAVE.public_key())
        cargar.cache_clear()


async def test_bff_sirve_interfaz_web_y_estado_resiliencia():
    s = Sistema()
    async with asgi(s.bff) as c:
        r_html = await c.get("/")
        r_est = await c.get("/v1/estado-resiliencia")
    assert r_html.status_code == 200 and "text/html" in r_html.headers["content-type"]
    assert "PetCare Connect" in r_html.text and "navigator.geolocation" in r_html.text
    assert r_est.status_code == 200 and r_est.json()["breakers"]["negocios"] == "CLOSED"


async def test_bff_proxy_completo_negocios_crud():
    s = Sistema()
    luna = h(token(sub="luna", scope=SCOPES_NEGOCIO))
    async with asgi(s.bff) as c:
        creado = await c.post("/v1/negocios", json=NEGOCIO, headers=luna)
        assert creado.status_code == 201
        nid = creado.json()["id"]
        mios = await c.get("/v1/negocios/mios", headers=luna)
        assert mios.status_code == 200 and len(mios.json()) == 1
        editado = await c.patch(f"/v1/negocios/{nid}", json={"visible": False}, headers=luna)
        assert editado.status_code == 200 and editado.json()["visible"] is False
        assert (await c.get(f"/v1/negocios/{nid}", headers=h(token()))).status_code == 404


async def test_geocodificar_here_nominatim_y_fallback(monkeypatch):
    # 1. Fallback local cuando falla el proveedor externo
    s_caido = Sistema()
    from bff_usuario.main import crear_app as crear_bff
    from tests.helpers import transporte_caido

    monkeypatch.setenv("PC_GEOCODER_URL", "http://geocoder.test/search")
    cargar.cache_clear()
    try:
        app_caido = crear_bff(transporte_geocoder=transporte_caido())
        async with asgi(app_caido) as c:
            r = await c.get("/v1/geocodificar", params={"q": "Chapinero"}, headers=h(token()))
        assert r.status_code == 200 and r.json()["degradado"] is True and r.json()["fuente"] == "fallback_local"

        # 2. Proveedor Nominatim (OpenStreetMap)
        nom = httpx.MockTransport(
            lambda req: httpx.Response(200, json=[{"lat": "4.6967", "lon": "-74.0308", "display_name": "Usaquén, Bogotá"}])
        )
        app_nom = crear_bff(transporte_geocoder=nom)
        async with asgi(app_nom) as c:
            r2 = await c.get("/v1/geocodificar", params={"q": "Usaquén"}, headers=h(token()))
        assert r2.status_code == 200 and r2.json()["fuente"] == "nominatim_osm" and r2.json()["degradado"] is False

        # 3. Proveedor HERE API (cuando PC_HERE_API_KEY está configurada)
        monkeypatch.setenv("PC_HERE_API_KEY", "clave-demo-here")
        cargar.cache_clear()
        here = httpx.MockTransport(
            lambda req: httpx.Response(200, json={"items": [{"title": "Parque 93", "position": {"lat": 4.6767, "lng": -74.0483}}]})
        )
        app_here = crear_bff(transporte_geocoder=here)
        async with asgi(app_here) as c:
            r3 = await c.get("/v1/geocodificar", params={"q": "Parque 93"}, headers=h(token()))
        assert r3.status_code == 200 and r3.json()["fuente"] == "here_api" and r3.json()["lat"] == 4.6767
    finally:
        cargar.cache_clear()


def test_presupuesto_render_plan_gratuito_mantiene_invariante():
    espera = espera_total_maxima_ms(2, 100, 400)
    lectura = peor_caso_ms(15000, 60000, 2, espera)
    assert lectura + 100 <= 180000
    hijo_escr = peor_caso_ms(15000, 60000) + 150
    assert hijo_escr <= 90000


def test_artefactos_despliegue_nube_y_ci():
    assert (RAIZ / ".python-version").read_text(encoding="utf-8").strip() == "3.13"
    render = (RAIZ / "render.yaml").read_text(encoding="utf-8")
    for srv in ("pc-negocios", "pc-solicitudes", "pc-bff"):
        assert srv in render
    assert "plan: free" in render and "sync: false" in render
    assert not re.search(r"postgresql://[^$\s]+:[^$\s]+@", render)
    ci = (RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "postgres:17" in ci and "pytest" in ci
