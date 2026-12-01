"""B1 — Configuración: obligatorios, secretos ocultos, inmutabilidad y cero valores en el código."""
import pathlib
import re

import pytest
from pydantic import ValidationError

from nucleo.config import AjustesBff, AjustesComunes, AjustesNegocios

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def test_falta_variable_obligatoria_el_servicio_no_arranca(monkeypatch):
    monkeypatch.delenv("PC_JWT_AUDIENCE")
    with pytest.raises(ValidationError) as e:
        AjustesComunes(_env_file=None)
    assert "jwt_audience" in str(e.value)


def test_servicio_de_datos_exige_su_cadena_de_conexion(monkeypatch):
    monkeypatch.delenv("PC_BASE_DATOS_URL")
    with pytest.raises(ValidationError):
        AjustesNegocios(_env_file=None)


def test_bff_exige_las_urls_de_sus_dependencias(monkeypatch):
    monkeypatch.delenv("PC_URL_SOLICITUDES")
    with pytest.raises(ValidationError):
        AjustesBff(_env_file=None)


def test_secreto_no_se_filtra_a_repr_ni_a_logs(monkeypatch):
    monkeypatch.setenv("PC_BASE_DATOS_URL", "postgresql://u:SUPERSECRETA@db/x")
    a = AjustesNegocios(_env_file=None)
    assert "SUPERSECRETA" not in repr(a) and "SUPERSECRETA" not in str(a)
    assert "SUPERSECRETA" in a.base_datos_url.get_secret_value()


def test_configuracion_inmutable():
    a = AjustesComunes(_env_file=None)
    with pytest.raises(ValidationError):
        a.jwt_audience = "otro"  # frozen=True


def test_umbrales_vienen_de_la_configuracion(monkeypatch):
    monkeypatch.setenv("PC_BREAKER_MINIMO", "3")
    monkeypatch.setenv("PC_REINTENTOS_INTENTOS", "3")
    a = AjustesBff(_env_file=None)
    assert a.breaker_minimo == 3 and a.reintentos_intentos == 3


def test_no_hay_urls_ni_claves_escritas_en_el_codigo():
    """Búsqueda de secretos: ningún servicio lleva URLs, DSN ni claves en sus cadenas."""
    patron = re.compile(r"""["'](https?://|postgres(ql)?://)|BEGIN (RSA )?PRIVATE KEY|password\s*=\s*["'][^"']""", re.I)
    hallazgos = []
    for carpeta in ("nucleo", "negocios_service", "solicitudes_service", "bff_usuario", "emisor_dev"):
        for f in (RAIZ / carpeta).glob("*.py"):
            for n, linea in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                # localhost = la sonda de healthcheck consultando SU PROPIO contenedor; no es una dependencia
                if patron.search(linea) and "localhost" not in linea and not linea.lstrip().startswith("#"):
                    hallazgos.append(f"{f.name}:{n}: {linea.strip()}")
    assert hallazgos == []


def test_env_example_existe_y_env_esta_ignorado():
    assert (RAIZ / ".env.example").exists()
    assert re.search(r"^\.env$", (RAIZ / ".gitignore").read_text(), re.M)


@pytest.mark.parametrize("bad_iss", ["", "   ", "no-es-url", "https://auth.local/realm *", " https://auth.local "])
def test_jwt_issuer_invalido_impide_arranque(monkeypatch, bad_iss):
    monkeypatch.setenv("PC_JWT_ISSUER", bad_iss)
    with pytest.raises(ValidationError):
        AjustesComunes(_env_file=None)


@pytest.mark.parametrize("bad_aud", ["", "   ", "*", "petcare *", " petcare-api"])
def test_jwt_audience_invalida_impide_arranque(monkeypatch, bad_aud):
    monkeypatch.setenv("PC_JWT_AUDIENCE", bad_aud)
    with pytest.raises(ValidationError):
        AjustesComunes(_env_file=None)


def test_en_produccion_jwt_issuer_exige_https(monkeypatch):
    monkeypatch.setenv("PC_ENTORNO", "prod")
    monkeypatch.setenv("PC_JWT_ISSUER", "http://auth.inseguro.local/realms/pc")
    with pytest.raises(ValidationError):
        AjustesComunes(_env_file=None)
