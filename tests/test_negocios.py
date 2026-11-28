"""Servicio de negocios: búsqueda por cercanía y servicio, ocultos y propiedad."""
from tests.helpers import NEGOCIO, SCOPES_NEGOCIO, Sistema, asgi, h, token


async def _con_negocios(s, c):
    luna = h(token(sub="luna", scope=SCOPES_NEGOCIO))
    cerca = await c.post("/v1/negocios", json=NEGOCIO, headers=luna)
    lejos = await c.post("/v1/negocios", json={**NEGOCIO, "nombre": "Pet Sur", "descripcion": "Alimento y accesorios", "lat": 4.50, "lng": -74.10,
                                              "servicios": ["comida de perro"], "tipo": "TIENDA"}, headers=luna)
    assert cerca.status_code == lejos.status_code == 201
    return cerca.json()["id"], lejos.json()["id"]


async def test_busca_por_servicio_sin_importar_tildes_ni_mayusculas():
    s = Sistema()
    async with asgi(s.negocios) as c:
        await _con_negocios(s, c)
        r = await c.get("/v1/negocios", params={"q": "PELUQUERIA"}, headers=h(token()))
        assert r.status_code == 200
        assert [n["nombre"] for n in r.json()["items"]] == ["Veterinaria Luna"]


async def test_filtra_por_radio_y_ordena_por_distancia():
    s = Sistema()
    async with asgi(s.negocios) as c:
        await _con_negocios(s, c)
        cerca = await c.get("/v1/negocios", params={"lat": 4.651, "lng": -74.061, "radio_km": 2}, headers=h(token()))
        assert [n["nombre"] for n in cerca.json()["items"]] == ["Veterinaria Luna"]
        todos = await c.get("/v1/negocios", params={"lat": 4.651, "lng": -74.061, "radio_km": 50}, headers=h(token()))
        d = [n["distancia_km"] for n in todos.json()["items"]]
        assert len(d) == 2 and d == sorted(d) and d[0] < 1


async def test_filtra_por_tipo_y_servicio_exacto():
    s = Sistema()
    async with asgi(s.negocios) as c:
        await _con_negocios(s, c)
        r = await c.get("/v1/negocios", params={"servicio": "comida de perro", "tipo": "TIENDA"}, headers=h(token()))
        assert [n["nombre"] for n in r.json()["items"]] == ["Pet Sur"]


async def test_lat_sin_lng_es_422():
    s = Sistema()
    async with asgi(s.negocios) as c:
        r = await c.get("/v1/negocios", params={"lat": 4.6}, headers=h(token()))
        assert r.status_code == 422


async def test_la_respuesta_publica_no_revela_al_dueno():
    s = Sistema()
    async with asgi(s.negocios) as c:
        await _con_negocios(s, c)
        n = (await c.get("/v1/negocios", headers=h(token()))).json()["items"][0]
        assert "dueno" not in n and n["es_mio"] is False


async def test_el_dueno_sale_del_token_y_no_se_acepta_en_el_cuerpo():
    s = Sistema()
    async with asgi(s.negocios) as c:
        r = await c.post("/v1/negocios", json={**NEGOCIO, "dueno": "otro"}, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))
        assert r.status_code == 422  # extra="forbid": mass assignment bloqueado
        ok = await c.post("/v1/negocios", json=NEGOCIO, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))
        assert ok.json()["es_mio"] is True


async def test_negocio_oculto_solo_existe_para_su_dueno():
    s = Sistema()
    luna = h(token(sub="luna", scope=SCOPES_NEGOCIO))
    async with asgi(s.negocios) as c:
        nid = (await c.post("/v1/negocios", json=NEGOCIO, headers=luna)).json()["id"]
        await c.patch(f"/v1/negocios/{nid}", json={"visible": False}, headers=luna)
        assert (await c.get(f"/v1/negocios/{nid}", headers=h(token()))).status_code == 404
        assert (await c.get(f"/v1/negocios/{nid}", headers=luna)).status_code == 200
        assert (await c.get("/v1/negocios", headers=h(token()))).json()["total"] == 0


async def test_otro_negocio_no_puede_editar_el_mio_404():
    s = Sistema()
    async with asgi(s.negocios) as c:
        nid = (await c.post("/v1/negocios", json=NEGOCIO, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))).json()["id"]
        r = await c.patch(f"/v1/negocios/{nid}", json={"descripcion": "hackeado"},
                          headers=h(token(sub="otro-negocio", scope=SCOPES_NEGOCIO)))
        assert r.status_code == 404


async def test_servicios_se_normalizan_y_no_se_repiten():
    s = Sistema()
    async with asgi(s.negocios) as c:
        r = await c.post("/v1/negocios", json={**NEGOCIO, "servicios": [" Baño ", "baño", "BAÑO"]},
                         headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))
        assert r.json()["servicios"] == ["baño"]
