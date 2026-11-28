"""C3/C4 — BFF: agregación en paralelo, fuente crítica vs opcional, degradación y versionado."""
import asyncio

import httpx

from tests.helpers import (NEGOCIO, SCOPES_NEGOCIO, Sistema, asgi, h, token, transporte_caido,
                           transporte_con_estados)

LUNA = token(sub="luna", scope=SCOPES_NEGOCIO)


async def _sistema_con_negocio(**kw):
    s = Sistema(**kw)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=s.negocios), base_url="http://x") as c:
        await c.post("/v1/negocios", json=NEGOCIO, headers=h(LUNA))
    return s


async def test_inicio_completo_agrega_negocios_y_mis_solicitudes():
    s = await _sistema_con_negocio()
    async with asgi(s.bff) as c:
        await c.post("/v1/solicitudes", json={"negocio_id": 1, "mensaje": "Hola, necesito cita", "telefono": "3001234567"}, headers=h(token()))
        r = await c.get("/v1/inicio", params={"lat": 4.65, "lng": -74.06}, headers=h(token()))
    b = r.json()
    assert r.status_code == 200 and b["degradado"] is False and "X-Degradado" not in r.headers
    assert len(b["negocios"]) == 1 and len(b["mis_solicitudes"]) == 1 and b["fuentes_no_disponibles"] == []


async def test_degradacion_parcial_si_cae_la_fuente_opcional():
    s = await _sistema_con_negocio(sol_transporte=transporte_caido())
    async with asgi(s.bff) as c:
        r = await c.get("/v1/inicio", headers=h(token()))
    b = r.json()
    assert r.status_code == 200 and b["degradado"] is True
    assert r.headers["X-Degradado"] == "solicitudes" and b["fuentes_no_disponibles"] == ["solicitudes"]
    assert b["mis_solicitudes"] is None  # no se inventa nada
    assert len(b["negocios"]) == 1  # la parte sana sigue llegando


async def test_503_si_cae_la_fuente_critica():
    s = Sistema(neg_transporte=transporte_caido())
    async with asgi(s.bff) as c:
        r = await c.get("/v1/inicio", headers=h(token()))
    assert r.status_code == 503 and r.json()["fuente_critica"] == "negocios"


async def test_la_agregacion_es_paralela_no_secuencial():
    """Cada fuente tarda 0,3 s: en paralelo el total ronda 0,3 s; en secuencia, 0,6 s."""
    async def lenta(req):
        await asyncio.sleep(0.3)
        return httpx.Response(200, json={"items": []} if "negocios" in req.url.path else [])

    s = Sistema(neg_transporte=httpx.MockTransport(lenta), sol_transporte=httpx.MockTransport(lenta))
    async with asgi(s.bff) as c:
        t0 = asyncio.get_running_loop().time()
        r = await c.get("/v1/inicio", headers=h(token()))
        total = asyncio.get_running_loop().time() - t0
    assert r.status_code == 200 and total < 0.55


async def test_lectura_se_reintenta_ante_503_transitorio():
    t = transporte_con_estados([503, 200])
    s = Sistema(neg_transporte=httpx.MockTransport(lambda r: httpx.Response(200, json={"items": []})), sol_transporte=t)
    async with asgi(s.bff) as c:
        r = await c.get("/v1/solicitudes/mias", headers=h(token()))
    assert r.status_code == 200 and t.llamadas["n"] == 2


async def test_escritura_no_se_reintenta_y_falla_con_503_honesto():
    t = transporte_con_estados([503])
    s = Sistema(sol_transporte=t)
    async with asgi(s.bff) as c:
        r = await c.post("/v1/solicitudes", json={"negocio_id": 1, "mensaje": "hola amigo", "telefono": "3001234567"}, headers=h(token()))
    assert r.status_code == 503 and t.llamadas["n"] == 1  # un POST no es idempotente


async def test_el_bff_relaya_201_404_y_409_de_solicitudes():
    s = await _sistema_con_negocio()
    cuerpo = {"negocio_id": 1, "mensaje": "Quiero cita", "telefono": "3001234567"}
    async with asgi(s.bff) as c:
        assert (await c.post("/v1/solicitudes", json=cuerpo, headers=h(token()))).status_code == 201
        assert (await c.post("/v1/solicitudes", json=cuerpo, headers=h(token()))).status_code == 409
        assert (await c.post("/v1/solicitudes", json={**cuerpo, "negocio_id": 77}, headers=h(token(sub="beto")))).status_code == 404


async def test_v0_declara_deprecacion_con_deprecation_y_sunset():
    s = Sistema()
    async with asgi(s.bff) as c:
        r = await c.get("/v0/inicio")
    assert r.headers["Deprecation"] == "true" and "Sunset" in r.headers
    assert 'rel="successor-version"' in r.headers["Link"]


async def test_bff_valida_el_token_en_el_borde_401_y_403():
    s = Sistema()
    async with asgi(s.bff) as c:
        assert (await c.get("/v1/inicio", headers={"Authorization": "Bearer abc"})).status_code == 401
        assert (await c.get("/v1/inicio")).status_code == 401
        solo_leer = token(scope="negocios:leer")  # le falta solicitudes:leer
        assert (await c.get("/v1/inicio", headers=h(solo_leer))).status_code == 403
