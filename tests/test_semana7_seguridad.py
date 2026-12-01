"""F1–F3 — JWT completo, scopes (401/403) y anti-BOLA, con casos de ataque."""
import time

import jwt
import pytest

from tests.helpers import (CLAVE, ISSUER, NEGOCIO, OTRA, SCOPES_NEGOCIO, Sistema, asgi, h, token)


def _ataques():
    ahora = int(time.time())
    base = {"sub": "x", "aud": "petcare-api", "iss": ISSUER, "iat": ahora, "nbf": ahora, "exp": ahora + 300,
            "scope": "negocios:leer"}
    return {
        "audiencia_ajena": token(aud="otro-servicio"),
        "audiencia_vacia": token(aud=""),
        "audiencia_multiple_replay": token(aud=["petcare-api", "otro-servicio"]),
        "audiencia_lista_unica": token(aud=["petcare-api"]),
        "audiencia_lista_vacia": token(aud=[]),
        "audiencia_mayusculas": token(aud="PETCARE-API"),
        "audiencia_con_espacios": token(aud=" petcare-api "),
        "emisor_ajeno": token(iss="https://malo.example/realm"),
        "emisor_vacio": token(iss=""),
        "emisor_prefijo_spoofing": token(iss=ISSUER + "/otro"),
        "emisor_subdominio_spoofing": token(iss=ISSUER + ".malo.example"),
        "emisor_slash_final": token(iss=ISSUER + "/"),
        "emisor_mayusculas": token(iss=ISSUER.upper()),
        "emisor_lista": token(iss=[ISSUER]),
        "vencido": token(exp_en=-3600),
        "firma_de_otra_clave": token(clave=OTRA),
        "aun_no_vigente": token(nbf_en=3600),
        "sin_kid": token(kid=None),
        "kid_vacio": token(kid="   "),
        "typ_invalido": token(typ="logout+jwt"),
        "kid_distinto_y_firma_ajena": token(clave=OTRA, kid="otro"),
        "alg_none": jwt.encode(base, None, algorithm="none", headers={"kid": "k1"}),
        "sin_sub": token(quitar=("sub",)),
        "sub_vacio": token(sub="   "),
        "sin_exp": token(quitar=("exp",)),
        "sin_nbf": token(quitar=("nbf",)),
        "sin_iat": token(quitar=("iat",)),
        "sin_aud": token(quitar=("aud",)),
        "sin_iss": token(quitar=("iss",)),
        "basura": "esto.no.es.un.jwt",
    }


@pytest.mark.parametrize("caso", list(_ataques()))
async def test_token_invalido_es_401(caso):
    s = Sistema()
    async with asgi(s.negocios) as c:
        r = await c.get("/v1/negocios", headers=h(_ataques()[caso]))
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer"


async def test_confusion_de_algoritmo_hs256_firmado_con_la_clave_publica_es_401():
    """Ataque clásico: el atacante firma con HMAC usando la clave PÚBLICA como secreto.
    El servidor fija RS256 y jamás lee `alg` del token, así que lo rechaza."""
    import base64, hashlib, hmac, json
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    pem = CLAVE.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    b64 = lambda d: base64.urlsafe_b64encode(d).rstrip(b"=")
    ahora = int(time.time())
    cab = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "k1"}).encode())
    cuerpo = b64(json.dumps({"sub": "x", "aud": "petcare-api", "iss": ISSUER, "iat": ahora, "nbf": ahora,
                             "exp": ahora + 60, "scope": "negocios:leer"}).encode())
    firma = b64(hmac.new(pem, cab + b"." + cuerpo, hashlib.sha256).digest())
    t = (cab + b"." + cuerpo + b"." + firma).decode()
    s = Sistema()
    async with asgi(s.negocios) as c:
        assert (await c.get("/v1/negocios", headers=h(t))).status_code == 401


async def test_sin_token_es_401():
    s = Sistema()
    async with asgi(s.negocios) as c:
        assert (await c.get("/v1/negocios")).status_code == 401


async def test_tolerancia_de_reloj_acepta_un_token_recien_vencido():
    s = Sistema()
    async with asgi(s.negocios) as c:
        assert (await c.get("/v1/negocios", headers=h(token(exp_en=-10)))).status_code == 200  # leeway 30 s
        assert (await c.get("/v1/negocios", headers=h(token(exp_en=-120)))).status_code == 401


async def test_scope_insuficiente_es_403_y_no_401():
    s = Sistema()
    async with asgi(s.negocios) as c:
        solo_leer = h(token(scope="negocios:leer"))
        assert (await c.post("/v1/negocios", json=NEGOCIO, headers=solo_leer)).status_code == 403
    async with asgi(s.solicitudes) as c:
        assert (await c.get("/v1/solicitudes/recibidas", headers=h(token()))).status_code == 403  # usuario sin atender


async def test_bola_el_usuario_b_recibe_404_sobre_la_solicitud_del_usuario_a():
    s = Sistema()
    luna = h(token(sub="luna", scope=SCOPES_NEGOCIO))
    async with asgi(s.negocios) as c:
        await c.post("/v1/negocios", json=NEGOCIO, headers=luna)
    async with asgi(s.solicitudes) as c:
        sid = (await c.post("/v1/solicitudes", json={"negocio_id": 1, "mensaje": "Quiero cita", "telefono": "3001234567"},
                            headers=h(token(sub="ana")))).json()["id"]
        assert (await c.get(f"/v1/solicitudes/{sid}", headers=h(token(sub="ana")))).status_code == 200
        assert (await c.get(f"/v1/solicitudes/{sid}", headers=h(token(sub="beto")))).status_code == 404
        # 404 y no 403: ni siquiera se revela que existe
        assert (await c.get("/v1/solicitudes/9999", headers=h(token(sub="beto")))).status_code == 404


async def test_bola_en_negocios_no_se_edita_lo_ajeno():
    s = Sistema()
    async with asgi(s.negocios) as c:
        nid = (await c.post("/v1/negocios", json=NEGOCIO, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))).json()["id"]
        r = await c.patch(f"/v1/negocios/{nid}", json={"visible": False},
                          headers=h(token(sub="intruso", scope=SCOPES_NEGOCIO)))
        assert r.status_code == 404
        assert (await c.get(f"/v1/negocios/{nid}", headers=h(token()))).status_code == 200  # sigue visible


async def test_el_endpoint_de_salud_y_metricas_no_exigen_token_pero_los_de_negocio_si():
    s = Sistema()
    async with asgi(s.negocios) as c:
        assert (await c.get("/health/live")).status_code == 200
        assert (await c.get("/v1/negocios/1")).status_code == 401


@pytest.mark.parametrize(
    "caso",
    ["audiencia_ajena", "audiencia_multiple_replay", "sin_aud", "emisor_ajeno", "emisor_prefijo_spoofing", "sin_iss"],
)
async def test_validacion_estricta_aud_e_iss_en_los_tres_servicios(caso):
    """Defensa en profundidad: BFF, negocios y solicitudes rechazan aud/iss inválidos con 401."""
    s = Sistema()
    mal_token = _ataques()[caso]
    for app, ruta in (
        (s.bff, "/v1/inicio"),
        (s.negocios, "/v1/negocios"),
        (s.solicitudes, "/v1/solicitudes/mias"),
    ):
        async with asgi(app) as c:
            r = await c.get(ruta, headers=h(mal_token))
        assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer", f"{caso} falló en {ruta}"


async def test_rechazo_aud_e_iss_registra_auditoria_sin_filtrar_el_token(capsys):
    s = Sistema()
    t_aud = token(aud=["petcare-api", "otro"])
    t_iss = token(iss=ISSUER + "/")
    async with asgi(s.negocios) as c:
        r1 = await c.get("/v1/negocios", headers=h(t_aud))
        r2 = await c.get("/v1/negocios", headers=h(t_iss))
    assert r1.status_code == 401 and r2.status_code == 401
    salida = capsys.readouterr().out
    assert "InvalidAudienceError" in salida
    assert "InvalidIssuerError" in salida
    # Jamás debe aparecer el JWT crudo en los logs
    assert t_aud not in salida and t_iss not in salida


async def test_typ_at_jwt_valido_es_aceptado():
    s = Sistema()
    async with asgi(s.negocios) as c:
        r = await c.get("/v1/negocios", headers=h(token(typ="at+jwt")))
    assert r.status_code == 200
