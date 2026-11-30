"""F1–F3 / C3 — Validación de JWT (JWKS o clave pública PEM), scopes y dueño desde el token.

Validación completa, en este orden:
  1. El token trae `kid`; si no, se rechaza (también cubre `alg: none`).
  2. La clave pública sale del proveedor de pruebas, del JWKS (caché con TTL) o de `PC_JWT_PUBLIC_KEY`.
  3. El algoritmo lo fija el SERVIDOR (config), nunca el encabezado del token.
  4. Se verifica la firma.  5. `iss` debe ser el emisor esperado.
  6. `aud` debe ser este sistema (un token emitido para otro servicio se rechaza).
  7. `exp` y `nbf` con tolerancia de reloj (leeway).  8. Claims obligatorios presentes.
401 = no sé quién eres (token ausente o inválido). 403 = sé quién eres, pero no te alcanza.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import jwt
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, SecurityScopes
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError
from pydantic import BaseModel, ConfigDict

from nucleo.config import AjustesComunes, cargar

bearer = HTTPBearer(auto_error=False)  # el 401 lo damos nosotros, con WWW-Authenticate

ProveedorClave = Callable[[str], object]
_proveedor: ProveedorClave | None = None
_jwks: tuple[str, PyJWKClient] | None = None

CLAIMS_OBLIGATORIOS = ["exp", "nbf", "iat", "iss", "aud", "sub"]


def fijar_proveedor_clave(p: ProveedorClave | None) -> None:
    """Solo para pruebas: entrega la clave pública sin descargar el JWKS."""
    global _proveedor
    _proveedor = p


def _clave_por_jwks(url: str, kid: str) -> object:
    global _jwks
    if _jwks is None or _jwks[0] != url:
        _jwks = (url, PyJWKClient(url, cache_keys=True, lifespan=300, timeout=2))
    # kid desconocido -> PyJWKClientError (subclase de PyJWTError) -> 401
    return _jwks[1].get_signing_key(kid).key


def _clave_configurada(cfg: AjustesComunes, kid: str) -> object:
    if cfg.jwt_jwks_url.strip():
        return _clave_por_jwks(cfg.jwt_jwks_url.strip(), kid)
    if cfg.jwt_public_key.strip():
        return cfg.jwt_public_key.replace("\\n", "\n")
    raise jwt.InvalidKeyError("Sin clave pública ni JWKS configurado")


class Identidad(BaseModel):
    model_config = ConfigDict(frozen=True)
    sub: str
    scopes: frozenset[str] = frozenset()


def decodificar(token: str) -> dict:
    cfg = cargar(AjustesComunes)
    kid = jwt.get_unverified_header(token).get("kid")
    if not kid:
        raise jwt.InvalidTokenError("falta kid")
    clave = _proveedor(kid) if _proveedor else _clave_configurada(cfg, kid)
    return jwt.decode(
        token,
        clave,
        algorithms=[cfg.jwt_algoritmo],  # FIJO: nunca leer `alg` del propio token
        audience=cfg.jwt_audience,
        issuer=cfg.jwt_issuer,
        leeway=cfg.jwt_tolerancia_s,
        options={"require": CLAIMS_OBLIGATORIOS},
    )


def _no_autenticado() -> HTTPException:
    # Mensaje genérico: no revelar si falló la firma, el emisor o la expiración.
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Token inválido o ausente",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def identidad_actual(
    alcances: SecurityScopes,
    cred: HTTPAuthorizationCredentials | None = Security(bearer),
) -> Identidad:
    if cred is None:
        raise _no_autenticado()
    try:
        # to_thread: la primera descarga del JWKS es E/S bloqueante y no debe frenar el bucle.
        claims = await asyncio.to_thread(decodificar, cred.credentials)
    except PyJWKClientConnectionError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Emisor de claves no disponible") from exc
    except jwt.PyJWTError as exc:
        raise _no_autenticado() from exc
    otorgados = frozenset(str(claims.get("scope", "")).split())
    faltan = set(alcances.scopes) - otorgados
    if faltan:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Faltan scopes: {sorted(faltan)}")
    return Identidad(sub=str(claims["sub"]), scopes=otorgados)
