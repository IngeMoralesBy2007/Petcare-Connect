"""B1 — Configuración externalizada, tipada e inmutable (Twelve-Factor, factor III).

Reglas del proyecto:
  * Ninguna URL, clave ni umbral vive en el código de los servicios: todo sale de aquí.
  * Los valores OBLIGATORIOS no tienen valor por defecto: si falta uno, el servicio
    no arranca (pydantic lanza ValidationError al importar el módulo del servicio).
  * Los secretos son SecretStr: no aparecen en repr() ni en los logs.
  * frozen=True: nadie muta la configuración en caliente por accidente.
"""

from functools import lru_cache
from typing import Literal, TypeVar
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class _Base(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PC_",
        env_file=".env",
        frozen=True,
        extra="ignore",
    )


class AjustesComunes(_Base):
    """Lo que comparte todo servicio que valida tokens y emite telemetría."""

    entorno: Literal["dev", "test", "prod"] = "dev"
    # --- JWT (F1): algoritmo fijo y al menos una fuente de clave pública ---
    jwt_issuer: str
    jwt_audience: str
    jwt_jwks_url: str = ""
    jwt_public_key: str = ""  # PEM en una sola línea con \n (Render / producción)
    jwt_algoritmo: Literal["RS256", "ES256"] = "RS256"
    jwt_tolerancia_s: int = Field(default=30, ge=0, le=120)
    # --- Telemetría (E1/E2) ---
    trazas_consola: bool = False  # solo para depuración local: spans a stdout

    @field_validator("jwt_issuer")
    @classmethod
    def _validar_jwt_issuer(cls, v: str) -> str:
        limpio = v.strip()
        if not limpio or limpio != v or "*" in limpio or any(c.isspace() for c in limpio):
            raise ValueError("PC_JWT_ISSUER debe ser una URI no vacía, sin espacios ni comodines")
        u = urlparse(limpio)
        if u.scheme not in ("https", "http") or not u.netloc:
            raise ValueError("PC_JWT_ISSUER debe ser una URI http(s) válida con host")
        return limpio

    @field_validator("jwt_audience")
    @classmethod
    def _validar_jwt_audience(cls, v: str) -> str:
        limpio = v.strip()
        if not limpio or limpio != v or "*" in limpio or any(c.isspace() for c in limpio):
            raise ValueError("PC_JWT_AUDIENCE debe ser un identificador no vacío, sin espacios ni comodines")
        return limpio

    @model_validator(mode="after")
    def _exigir_clave_o_jwks(self) -> "AjustesComunes":
        if not self.jwt_jwks_url.strip() and not self.jwt_public_key.strip():
            raise ValueError("Defina PC_JWT_JWKS_URL o PC_JWT_PUBLIC_KEY")
        if self.entorno == "prod" and urlparse(self.jwt_issuer).scheme != "https":
            raise ValueError("En producción PC_JWT_ISSUER debe usar HTTPS")
        return self


class AjustesDatos(AjustesComunes):
    """Servicios core: cada uno con SU base de datos (nadie lee la de otro)."""

    base_datos_url: SecretStr  # obligatorio: lleva la contraseña
    # Neon se suspende tras 5 min de inactividad: timeout de 30 s tolera el despertar
    # y reciclado a 240 s renueva conexiones antes de que Neon las cierre.
    base_datos_timeout_s: float = Field(default=30.0, gt=0, le=60)
    base_datos_max_inactividad_s: float = Field(default=240.0, gt=0, le=600)


class _Resiliencia(_Base):
    """Presupuesto de tiempo y patrones de resiliencia (S3 y S5).

    Cada salto cabe en el del padre; lo comprueba tests/test_presupuesto.py.
    """

    # Presupuesto total de una petición que entra por el edge (milisegundos).
    presupuesto_total_ms: int = 2000
    # Reintentos (UNA sola capa: la del BFF) — solo lecturas idempotentes.
    reintentos_intentos: int = Field(default=2, ge=1, le=4)
    reintentos_base_ms: int = 100
    reintentos_tope_ms: int = 400
    # Circuit breaker de tres estados (uno por dependencia).
    breaker_umbral: float = Field(default=0.5, gt=0, le=1)
    breaker_minimo: int = Field(default=10, ge=1)
    breaker_ventana_s: float = 10.0
    breaker_reposo_s: float = 5.0
    breaker_pruebas: int = Field(default=2, ge=1)


class AjustesNegocios(AjustesDatos):
    cargar_semilla: bool = True  # negocios de ejemplo si la tabla está vacía
    instancia: str = ""  # nombre visible de la réplica (X-Instancia); vacío = nombre del contenedor


class AjustesSolicitudes(AjustesDatos, _Resiliencia):
    # Dependencia: negocios (para validar el negocio y saber de quién es).
    url_negocios: str  # obligatorio
    negocios_conexion_ms: int = 100
    negocios_lectura_ms: int = 300
    # Cuánto trabajo propio hace una petición (base de datos + validación), en ms.
    trabajo_propio_ms: int = 150


class AjustesBff(AjustesComunes, _Resiliencia):
    url_negocios: str  # obligatorio
    url_solicitudes: str  # obligatorio
    # Fuente crítica (negocios) y opcional (solicitudes): lecturas.
    negocios_conexion_ms: int = 150
    negocios_lectura_ms: int = 450
    solicitudes_conexion_ms: int = 150
    solicitudes_lectura_ms: int = 450
    # Escrituras (POST/PATCH): sin reintento y con más margen, porque solicitudes
    # a su vez consulta a negocios antes de guardar.
    solicitudes_escritura_lectura_ms: int = 900
    trabajo_propio_ms: int = 100  # validar JWT + agregar respuesta
    # Geocodificación y lugares cercanos (HERE API u OpenStreetMap Nominatim por entorno).
    geocoder_url: str = ""
    here_api_key: SecretStr = Field(default=SecretStr(""))
    geocoder_conexion_ms: int = 1000
    geocoder_lectura_ms: int = 2500
    # Opcional: URL del emisor local (solo desarrollo con Docker Compose).
    url_emisor: str = ""


class AjustesEmisor(_Base):
    """Emisor de tokens SOLO para desarrollo (sustituye a Keycloak en el laboratorio)."""

    issuer: str
    audience: str
    # "usuario:clave:rol" separados por coma. Obligatorio y secreto.
    usuarios: SecretStr
    ttl_s: int = Field(default=600, ge=30, le=3600)
    algoritmo: Literal["RS256"] = "RS256"


T = TypeVar("T", bound=_Base)


@lru_cache
def cargar(clase: type[T]) -> T:
    """Una instancia por clase. Lanza ValidationError si falta una variable obligatoria."""
    return clase()  # type: ignore[call-arg]
