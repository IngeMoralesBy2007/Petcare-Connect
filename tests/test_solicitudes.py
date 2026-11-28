"""Servicio de solicitudes: creación, duplicados, máquina de estados y privacidad."""
from tests.helpers import NEGOCIO, SCOPES_NEGOCIO, Sistema, asgi, h, token

LUNA = token(sub="luna", scope="negocios:leer negocios:escribir solicitudes:atender")
ANA = token(sub="ana")
BETO = token(sub="beto")
CUERPO = {"negocio_id": 1, "servicio": "peluquería", "mensaje": "Quiero cita para mi perro", "telefono": "300 123 4567"}


async def _montar():
    s = Sistema()
    async with asgi(s.negocios) as c:
        await c.post("/v1/negocios", json=NEGOCIO, headers=h(LUNA))
    return s


async def test_crea_solicitud_enviada_para_un_negocio_existente():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        r = await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))
        assert r.status_code == 201 and r.json()["estado"] == "ENVIADA"
        assert "telefono" not in r.json()  # el teléfono no se devuelve en la creación


async def test_negocio_inexistente_404():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        r = await c.post("/v1/solicitudes", json={**CUERPO, "negocio_id": 999}, headers=h(ANA))
        assert r.status_code == 404


async def test_segunda_solicitud_enviada_al_mismo_negocio_es_409():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        assert (await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))).status_code == 201
        assert (await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))).status_code == 409
        # otro usuario sí puede
        assert (await c.post("/v1/solicitudes", json=CUERPO, headers=h(BETO))).status_code == 201


async def test_datos_invalidos_422_y_el_usuario_no_viene_en_el_cuerpo():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        assert (await c.post("/v1/solicitudes", json={**CUERPO, "telefono": "abc"}, headers=h(ANA))).status_code == 422
        assert (await c.post("/v1/solicitudes", json={**CUERPO, "usuario": "beto"}, headers=h(ANA))).status_code == 422


async def test_el_negocio_ve_el_telefono_y_el_usuario_solo_lo_suyo():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))
        rec = (await c.get("/v1/solicitudes/recibidas", headers=h(LUNA))).json()
        assert len(rec) == 1 and rec[0]["telefono"] == "300 123 4567"
        mias = (await c.get("/v1/solicitudes/mias", headers=h(BETO))).json()
        assert mias == []


async def test_otro_negocio_no_ve_solicitudes_ajenas():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))
        otro = token(sub="otro-negocio", scope="negocios:leer negocios:escribir solicitudes:atender")
        assert (await c.get("/v1/solicitudes/recibidas", headers=h(otro))).json() == []
        r = await c.patch("/v1/solicitudes/1/estado", json={"estado": "CONTACTADA"}, headers=h(otro))
        assert r.status_code == 404


async def test_maquina_de_estados_enviada_contactada_cerrada():
    s = await _montar()
    async with asgi(s.solicitudes) as c:
        await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))
        r1 = await c.patch("/v1/solicitudes/1/estado", json={"estado": "CONTACTADA", "nota": "Llamé"}, headers=h(LUNA))
        assert r1.status_code == 200 and r1.json()["estado"] == "CONTACTADA"
        r2 = await c.patch("/v1/solicitudes/1/estado", json={"estado": "CERRADA"}, headers=h(LUNA))
        assert r2.json()["estado"] == "CERRADA"
        # estado final: no se puede volver atrás
        r3 = await c.patch("/v1/solicitudes/1/estado", json={"estado": "CONTACTADA"}, headers=h(LUNA))
        assert r3.status_code == 409
        # y tras cerrarse, el usuario puede enviar una nueva
        assert (await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))).status_code == 201


async def test_si_negocios_cae_no_se_puede_crear_503_y_no_se_guarda_nada():
    from tests.helpers import transporte_caido
    s = Sistema(neg_transporte=transporte_caido())
    async with asgi(s.solicitudes) as c:
        r = await c.post("/v1/solicitudes", json=CUERPO, headers=h(ANA))
        assert r.status_code == 503
    assert s.repo_sol.filas == {}  # sin verificar el negocio, no se inventa la solicitud
