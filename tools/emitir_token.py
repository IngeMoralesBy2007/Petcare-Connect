"""Emisor de claves y tokens JWT RS256 para demostración en producción (Parcial final).

Uso:
  python tools/emitir_token.py claves
      -> crea .claves/privada.pem y .claves/publica.pem (ignoradas por Git)
      -> imprime la línea que debes pegar en PC_JWT_PUBLIC_KEY en Render

  python tools/emitir_token.py token --sub ana --rol usuario
  python tools/emitir_token.py token --sub luna --rol negocio
  python tools/emitir_token.py token --sub docente --rol docente --minutos 60000
"""

from __future__ import annotations

import argparse
import pathlib
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

DIR = pathlib.Path(".claves")
PRIV = DIR / "privada.pem"
PUB = DIR / "publica.pem"

ROLES = {
    "usuario": "negocios:leer solicitudes:leer solicitudes:escribir",
    "negocio": "negocios:leer negocios:escribir solicitudes:atender",
    "docente": "negocios:leer negocios:escribir solicitudes:leer solicitudes:escribir solicitudes:atender",
}


def crear_claves() -> None:
    DIR.mkdir(exist_ok=True)
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    PRIV.write_bytes(
        k.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    PUB.write_bytes(
        k.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    una_linea = PUB.read_text(encoding="utf-8").strip().replace("\n", "\\n")
    print("Pegue este valor en PC_JWT_PUBLIC_KEY en Render (negocios, solicitudes y bff):\n")
    print(una_linea)


def emitir(sub: str, scope: str, aud: str, iss: str, minutos: int, kid: str = "pc-1") -> str:
    if not PRIV.exists():
        raise SystemExit("Error: no existe .claves/privada.pem. Ejecute primero: python tools/emitir_token.py claves")
    ahora = int(time.time())
    return jwt.encode(
        {
            "sub": sub,
            "scope": scope,
            "aud": aud,
            "iss": iss,
            "iat": ahora,
            "nbf": ahora,
            "exp": ahora + minutos * 60,
        },
        PRIV.read_text(encoding="utf-8"),
        algorithm="RS256",
        headers={"kid": kid},
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("claves")
    t = sp.add_parser("token")
    t.add_argument("--sub", default="ana")
    t.add_argument("--rol", choices=list(ROLES), default="usuario")
    t.add_argument("--scope", default="")
    t.add_argument("--aud", default="petcare-api")
    t.add_argument("--iss", default="https://auth.petcare.local/realms/pc")
    t.add_argument("--minutos", type=int, default=60)
    a = ap.parse_args()
    if a.cmd == "claves":
        crear_claves()
    else:
        alcance = a.scope.strip() or ROLES[a.rol]
        print(emitir(a.sub, alcance, a.aud, a.iss, a.minutos))
