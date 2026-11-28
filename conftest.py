"""Variables de entorno de PRUEBA (valores evidentes). Se fijan antes de importar los servicios."""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
for k, v in {
    "PC_ENTORNO": "test",
    "PC_JWT_ISSUER": "https://auth.petcare.test/realms/pc",
    "PC_JWT_AUDIENCE": "petcare-api",
    "PC_JWT_JWKS_URL": "http://emisor.test/.well-known/jwks.json",
    "PC_BASE_DATOS_URL": "postgresql://prueba:CAMBIEME@localhost:5432/prueba",
    "PC_URL_NEGOCIOS": "http://negocios.test",
    "PC_URL_SOLICITUDES": "http://solicitudes.test",
    "PC_USUARIOS": "ana:clave-ana:usuario,luna:clave-luna:negocio",
    "PC_ISSUER": "https://auth.petcare.test/realms/pc",
    "PC_AUDIENCE": "petcare-api",
}.items():
    os.environ.setdefault(k, v)
