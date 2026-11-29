"""B3/C1/C2/C4/G1 — Verificación estática del artefacto de despliegue (Compose y Dockerfile)."""
import pathlib
import re

RAIZ = pathlib.Path(__file__).resolve().parent.parent
COMPOSE = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
DOCKERFILE = (RAIZ / "Dockerfile").read_text(encoding="utf-8")


def _bloque_servicio(nombre: str) -> str:
    m = re.search(rf"^  {nombre}:\n((?:    .*\n|\n)*)", COMPOSE, re.M)
    assert m, f"no se encontró el servicio {nombre} en docker-compose.yml"
    return m.group(1)


def test_compose_v2_sin_clave_version():
    assert not re.search(r"^version\s*:", COMPOSE, re.M)


def test_solo_el_edge_publica_puertos_al_anfitrion():
    puertos = re.findall(r"^\s*ports\s*:", COMPOSE, re.M)
    assert len(puertos) == 1
    assert "ports:" in _bloque_servicio("edge")
    assert "--providers.docker.exposedbydefault=false" in _bloque_servicio("edge")


def test_servicios_core_tienen_replicas_y_aislamiento():
    assert "replicas: 2" in _bloque_servicio("negocios")
    assert "traefik.enable=true" not in _bloque_servicio("solicitudes")


def test_descubrimiento_por_nombre_sin_ips_y_healthchecks():
    assert not re.search(r"\b127\.0\.0\.1\b|\b192\.168\.|\b10\.\d+\.\d+\.\d+", COMPOSE)
    for srv in ("db_negocios", "db_solicitudes", "emisor", "negocios", "solicitudes", "bff"):
        assert "healthcheck:" in _bloque_servicio(srv), f"falta healthcheck en {srv}"


def test_rate_limit_y_no_access_log_configurados():
    bff = _bloque_servicio("bff")
    assert "ratelimit.average=" in bff and "ratelimit.burst=" in bff
    for srv in ("emisor", "negocios", "solicitudes", "bff"):
        assert "--no-access-log" in _bloque_servicio(srv)


def test_dockerfile_usa_python_313_y_usuario_no_root():
    assert "FROM python:3.13" in DOCKERFILE
    assert re.search(r"^USER\s+app\b", DOCKERFILE, re.M)
