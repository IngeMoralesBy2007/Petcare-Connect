"""F1–F3 / C3 — Validación estricta de JWT (JWKS o clave pública PEM), scopes y dueño desde el token.

Validación completa, en este orden (RFC 7519 + RFC 8725 JWT BCP):
  1. El encabezado trae `kid` (cadena no vacía) y, si incluye `typ`, debe ser `JWT` o `at+jwt`.
  2. La clave pública sale del proveedor de pruebas, del JWKS (caché con TTL) o de `PC_JWT_PUBLIC_KEY`.
  3. El algoritmo lo fija el SERVIDOR (config), nunca el encabezado del token (mitiga `alg: none` y HS256).
  4. Se verifica la firma y todas las banderas explícitas (`verify_signature`, `verify_iss`, `verify_aud`,
     `strict_aud`, `verify_exp`, `verify_nbf`, `verify_iat`).
  5. `iss` debe ser una cadena exacta (sensible a mayúsculas, sin prefijos ni slash sobrante) igual al emisor
     configurado, comparada en tiempo constante.
  6. `aud` debe ser una ÚNICA cadena exacta igual a la audiencia configurada (`strict_aud=True`): rechaza
     tokens multi-audiencia (listas), vacíos o emitidos para otro servicio.
  7. `exp` y `nbf` con tolerancia de reloj (leeway).  8. Claims obligatorios presentes y `sub` no vacío.
401 = no sé quién eres (token ausente o inválido). 403 = sé quién eres, pero no te alcanza.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import Callable

import jwt
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, SecurityScopes
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError
from pydantic import BaseModel, ConfigDict

from nucleo.config import AjustesComunes, cargar

log = logging.getLogger("seguridad")

bearer = HTTPBearer(auto_error=False)  # el 401 lo damos nosotros, con WWW-Authenticate

ProveedorClave = Callable[[str], object]
_proveedor: ProveedorClave | None = None
_jwks: tuple[str, PyJWKClient] | None = None

CLAIMS_OBLIGATORIOS = ["exp", "nbf", "iat", "iss", "aud", "sub"]
TIPOS_JWT_PERMITIDOS = frozenset({"jwt", "at+jwt"})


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


def _validar_claims_estrictos(claims: dict, cfg: AjustesComunes) -> None:
    """Defensa en profundidad sobre `iss`, `aud` y `sub` (RFC 7519 / RFC 8725)."""
    iss = claims.get("iss")
    if not isinstance(iss, str) or not hmac.compare_digest(iss, cfg.jwt_issuer):
        raise jwt.InvalidIssuerError("Claim iss inválido o no coincide exactamente con el emisor esperado")

    aud = claims.get("aud")
    # Audiencia única y exacta: rechaza listas multi-audiencia (evita confusión/reutilización entre servicios).
    if not isinstance(aud, str) or not hmac.compare_digest(aud, cfg.jwt_audience):
        raise jwt.InvalidAudienceError("Claim aud inválido: debe ser exactamente la audiencia de este servicio")

    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise jwt.InvalidTokenError("Claim sub ausente o vacío")


def decodificar(token: str) -> dict:
    cfg = cargar(AjustesComunes)
    encabezado = jwt.get_unverified_header(token)
    kid = encabezado.get("kid")
    if not isinstance(kid, str) or not kid.strip():
        raise jwt.InvalidTokenError("falta kid")
    typ = encabezado.get("typ")
    if typ is not None and (not isinstance(typ, str) or typ.lower() not in TIPOS_JWT_PERMITIDOS):
        raise jwt.InvalidTokenError("typ de JWT no permitido")

    clave = _proveedor(kid) if _proveedor else _clave_configurada(cfg, kid)
    claims = jwt.decode(
        token,
        clave,
        algorithms=[cfg.jwt_algoritmo],  # FIJO: nunca leer `alg` del propio token
        audience=cfg.jwt_audience,
        issuer=cfg.jwt_issuer,
        leeway=cfg.jwt_tolerancia_s,
        options={
            "require": CLAIMS_OBLIGATORIOS,
            "verify_signature": True,
            "verify_exp": True,
            "verify_nbf": True,
            "verify_iat": True,
            "verify_aud": True,
            "verify_iss": True,
            "strict_aud": True,
        },
    )
    _validar_claims_estrictos(claims, cfg)
    return claims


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
        # Log interno para auditoría (con trace_id), sin exponer el token ni el motivo al cliente.
        log.warning("jwt rechazado: %s", type(exc).__name__)
        raise _no_autenticado() from exc
    otorgados = frozenset(str(claims.get("scope", "")).split())
    faltan = set(alcances.scopes) - otorgados
    if faltan:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Faltan scopes: {sorted(faltan)}")
    return Identidad(sub=claims["sub"].strip(), scopes=otorgados)
