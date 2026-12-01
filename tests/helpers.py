"""Ayudas de prueba: tokens firmados, apps montadas en memoria y transportes que fallan."""
import time

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from bff_usuario.main import crear_app as crear_bff
from negocios_service.main import crear_app as crear_negocios
from negocios_service.repositorio import RepoMemoria as NegociosMem
from nucleo.seguridad import fijar_proveedor_clave
from solicitudes_service.main import crear_app as crear_solicitudes
from solicitudes_service.repositorio import RepoMemoria as SolicitudesMem

CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTRA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ISSUER = "https://auth.petcare.test/realms/pc"
AUDIENCE = "petcare-api"
SCOPES_USUARIO = "negocios:leer solicitudes:leer solicitudes:escribir"
SCOPES_NEGOCIO = "negocios:leer negocios:escribir solicitudes:atender"

fijar_proveedor_clave(lambda kid: CLAVE.public_key())


def token(sub="ana", scope=SCOPES_USUARIO, aud=AUDIENCE, iss=ISSUER, exp_en=300, nbf_en=0,
          clave=CLAVE, alg="RS256", kid="k1", quitar=(), typ=None):
    ahora = int(time.time())
    claims = {"sub": sub, "scope": scope, "aud": aud, "iss": iss, "iat": ahora,
              "nbf": ahora + nbf_en, "exp": ahora + exp_en}
    for k in quitar:
        claims.pop(k)
    headers = {}
    if kid:
        headers["kid"] = kid
    if typ is not None:
        headers["typ"] = typ
    return jwt.encode(claims, clave, algorithm=alg, headers=headers)


def h(t):
    return {"Authorization": f"Bearer {t}"}


def asgi(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x")


def transporte_caido():
    def f(req):
        raise httpx.ConnectError("caido")
    return httpx.MockTransport(f)


def transporte_con_estados(estados):
    """Responde con los estados dados, en orden, y cuenta las llamadas."""
    llamadas = {"n": 0}

    def f(req):
        i = min(llamadas["n"], len(estados) - 1)
        llamadas["n"] += 1
        st = estados[i]
        return httpx.Response(st, json=[] if st == 200 else {"error": "x"})
    t = httpx.MockTransport(f)
    t.llamadas = llamadas  # type: ignore[attr-defined]
    return t


class Sistema:
    """Los tres servicios conectados en memoria, como en Compose pero sin red."""

    def __init__(self, exportador=None, neg_transporte=None, sol_transporte=None, repo_neg=None, repo_sol=None):
        self.repo_neg = repo_neg or NegociosMem()
        self.repo_sol = repo_sol or SolicitudesMem()
        self.negocios = crear_negocios(repo=self.repo_neg, exportador=exportador, sembrar=False)
        self.solicitudes = crear_solicitudes(
            repo=self.repo_sol, exportador=exportador,
            transporte_negocios=neg_transporte or httpx.ASGITransport(app=self.negocios))
        self.bff = crear_bff(
            exportador=exportador,
            transporte_negocios=neg_transporte or httpx.ASGITransport(app=self.negocios),
            transporte_solicitudes=sol_transporte or httpx.ASGITransport(app=self.solicitudes))


NEGOCIO = {"nombre": "Veterinaria Luna", "tipo": "VETERINARIA", "descripcion": "Consulta y peluquería canina",
           "direccion": "Cra 10 # 20-30, Bogotá", "lat": 4.65, "lng": -74.06, "servicios": ["Peluquería", "vacunación"]}
