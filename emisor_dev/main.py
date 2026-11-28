"""Emisor de tokens SOLO para desarrollo (sustituye a Keycloak en el laboratorio).

Publica su clave pública por JWKS (con `kid`) y emite JWT RS256 para unos usuarios definidos
por variable de entorno. En producción se reemplaza por un proveedor OIDC real; el resto del
sistema no cambia, porque solo conoce la URL del JWKS, el emisor y la audiencia.
"""

from __future__ import annotations

import json
import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from nucleo.config import AjustesEmisor, cargar
from nucleo.metricas import instalar_metricas
from nucleo.salud import Salud
from nucleo.telemetria import configurar_logs

# Rol -> scopes. Es política de autorización, no un secreto.
SCOPES_POR_ROL = {
    "usuario": "negocios:leer solicitudes:leer solicitudes:escribir",
    "negocio": "negocios:leer negocios:escribir solicitudes:atender",
}


class Credenciales(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usuario: str
    clave: str


def _parsear(texto: str) -> dict[str, tuple[str, str]]:
    salida = {}
    for par in filter(None, (p.strip() for p in texto.split(","))):
        usuario, clave, rol = par.split(":")
        if rol not in SCOPES_POR_ROL:
            raise ValueError(f"rol desconocido: {rol}")
        salida[usuario] = (clave, rol)
    return salida


def crear_app() -> FastAPI:
    cfg = cargar(AjustesEmisor)
    usuarios = _parsear(cfg.usuarios.get_secret_value())
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    kid = uuid.uuid4().hex[:12]
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(privada.public_key()))
    jwk.update(kid=kid, use="sig", alg=cfg.algoritmo)

    salud = Salud({})
    salud.arrancado = True
    app = FastAPI(title="emisor-dev", version="1.0.0")
    app.include_router(salud.router)
    configurar_logs()
    instalar_metricas(app, "emisor-dev")

    @app.get("/.well-known/jwks.json")
    async def jwks() -> dict:
        return {"keys": [jwk]}

    @app.post("/token")
    async def token(c: Credenciales) -> dict:
        esperado = usuarios.get(c.usuario)
        if esperado is None or esperado[0] != c.clave:
            raise HTTPException(401, "Credenciales inválidas")
        ahora = int(time.time())
        t = jwt.encode(
            {"sub": c.usuario, "scope": SCOPES_POR_ROL[esperado[1]], "iss": cfg.issuer, "aud": cfg.audience,
             "iat": ahora, "nbf": ahora, "exp": ahora + cfg.ttl_s},
            privada, algorithm=cfg.algoritmo, headers={"kid": kid},
        )
        return {"access_token": t, "token_type": "Bearer", "expires_in": cfg.ttl_s}

    return app


app = crear_app()
