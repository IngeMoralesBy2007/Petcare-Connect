"""B2 — Tres sondas: live no consulta nada; ready solo mira la base PROPIA."""
import httpx

from tests.helpers import Sistema, asgi, transporte_caido


async def test_tres_sondas_responden():
    s = Sistema()
    async with s.negocios.router.lifespan_context(s.negocios):
        async with asgi(s.negocios) as c:
            assert (await c.get("/health/live")).status_code == 200
            assert (await c.get("/health/startup")).status_code == 200
            r = await c.get("/health/ready")
            assert r.status_code == 200 and r.json()["dependencias"] == {"datos": True}


async def test_startup_es_503_hasta_terminar_de_arrancar():
    s = Sistema()
    async with asgi(s.negocios) as c:  # sin lifespan: todavía «arrancando»
        assert (await c.get("/health/startup")).status_code == 503


async def test_se_apaga_la_base_propia_ready_503_y_live_200():
    s = Sistema()
    s.repo_neg.caida = True
    async with asgi(s.negocios) as c:
        assert (await c.get("/health/ready")).status_code == 503
        assert (await c.get("/health/live")).status_code == 200  # el proceso sigue vivo


async def test_ready_de_solicitudes_ignora_a_negocios():
    """Si negocios cae, solicitudes sigue READY: la degradación de un vecino no es mi caída."""
    s = Sistema(neg_transporte=transporte_caido())
    async with asgi(s.solicitudes) as c:
        r = await c.get("/health/ready")
        assert r.status_code == 200 and list(r.json()["dependencias"]) == ["datos"]


async def test_ready_del_bff_no_consulta_a_nadie():
    s = Sistema(neg_transporte=transporte_caido(), sol_transporte=transporte_caido())
    async with asgi(s.bff) as c:
        assert (await c.get("/health/ready")).status_code == 200


async def test_con_la_base_caida_un_endpoint_responde_503_no_500():
    from tests.helpers import SCOPES_USUARIO, h, token
    s = Sistema()
    s.repo_neg.caida = True
    async with asgi(s.negocios) as c:
        r = await c.get("/v1/negocios", headers=h(token(scope=SCOPES_USUARIO)))
        assert r.status_code == 503
