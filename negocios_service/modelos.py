"""Modelos del servicio de negocios (dominio de PetCare Connect)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Tipo = Literal["VETERINARIA", "TIENDA", "AMBOS"]
Servicio = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=2, max_length=40)]


def _unicos(valores: list[str]) -> list[str]:
    return list(dict.fromkeys(valores))


class NuevoNegocio(BaseModel):
    # extra="forbid": el dueño NO puede venir en el cuerpo (mass assignment / BOLA).
    model_config = ConfigDict(extra="forbid")
    nombre: str = Field(min_length=2, max_length=80)
    tipo: Tipo
    descripcion: str = Field(default="", max_length=500)
    direccion: str = Field(min_length=5, max_length=160)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    servicios: list[Servicio] = Field(default_factory=list, max_length=15)

    @field_validator("servicios")
    @classmethod
    def _sin_repetidos(cls, v: list[str]) -> list[str]:
        return _unicos(v)


class CambioNegocio(BaseModel):
    model_config = ConfigDict(extra="forbid")
    descripcion: str | None = Field(default=None, max_length=500)
    servicios: list[Servicio] | None = Field(default=None, max_length=15)
    visible: bool | None = None

    @field_validator("servicios")
    @classmethod
    def _sin_repetidos(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _unicos(v)


class Negocio(BaseModel):
    """Representación pública. NO incluye el `sub` del dueño: solo `es_mio`."""

    id: int
    nombre: str
    tipo: Tipo
    descripcion: str
    direccion: str
    lat: float
    lng: float
    servicios: list[str]
    visible: bool
    es_mio: bool = False
    distancia_km: float | None = None
