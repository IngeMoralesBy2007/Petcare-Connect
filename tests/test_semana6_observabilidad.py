"""E1–E3 — Logs JSON con trace_id, traza que cruza tres servicios y métricas de baja cardinalidad."""
import json
import logging

from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from nucleo.telemetria import FormatoJson, enmascarar
from tests.helpers import NEGOCIO, SCOPES_NEGOCIO, Sistema, asgi, h, token


def _sistema_con_exportador():
    exp = InMemorySpanExporter()
    s = Sistema()
    for app in (s.bff, s.negocios, s.solicitudes):
        app.state.proveedor_trazas.add_span_processor(SimpleSpanProcessor(exp))
    return s, exp


async def test_una_traza_cruza_bff_solicitudes_y_negocios():
    """E2: un POST por el BFF produce spans de TRES servicios con el MISMO trace_id (W3C)."""
    s, exp = _sistema_con_exportador()
    async with asgi(s.negocios) as c:
        await c.post("/v1/negocios", json=NEGOCIO, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))
    exp.clear()
    async with asgi(s.bff) as c:
        r = await c.post("/v1/solicitudes", json={"negocio_id": 1, "mensaje": "Quiero cita", "telefono": "3001234567"},
                         headers=h(token()))
    assert r.status_code == 201
    spans = exp.get_finished_spans()
    servicios = {sp.resource.attributes["service.name"] for sp in spans}
    assert {"bff-usuario", "solicitudes-service", "negocios-service"} <= servicios
    assert len({sp.context.trace_id for sp in spans}) == 1  # una sola traza de punta a punta


async def test_el_log_lleva_el_trace_id_de_la_traza_entrante():
    """E1: el log estructurado hereda el trace_id del `traceparent` que llega."""
    s, exp = _sistema_con_exportador()
    capturado = {}

    @s.negocios.get("/sonda-log")
    async def sonda():
        rec = logging.LogRecord("t", logging.INFO, "", 0, "hola", None, None)
        capturado["log"] = json.loads(FormatoJson().format(rec))
        return {}

    async with asgi(s.negocios) as c:
        await c.get("/sonda-log", headers={"traceparent": "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"})
    assert capturado["log"]["trace_id"] == "0af7651916cd43dd8448eb211c80319c"
    assert len(capturado["log"]["span_id"]) == 16


def test_los_datos_personales_salen_enmascarados_del_log():
    assert enmascarar("llamar al 300 123 4567") == "llamar al ******4567"
    assert enmascarar("escribe a juan.perez@correo.com") == "escribe a j***@correo.com"
    rec = logging.LogRecord("t", logging.INFO, "", 0, "tel %s correo %s", ("3001234567", "ana@x.co"), None)
    linea = FormatoJson().format(rec)
    assert "3001234567" not in linea and "ana@x.co" not in linea


async def test_el_servicio_no_registra_el_telefono_en_claro(capsys):
    s = Sistema()
    async with asgi(s.negocios) as c:
        await c.post("/v1/negocios", json=NEGOCIO, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))
    async with asgi(s.solicitudes) as c:
        await c.post("/v1/solicitudes", json={"negocio_id": 1, "mensaje": "Quiero cita", "telefono": "3001234567"},
                     headers=h(token()))
    salida = capsys.readouterr().out
    assert "solicitud 1 creada" in salida and "3001234567" not in salida


async def test_metricas_red_usan_la_plantilla_de_ruta_no_el_id():
    """E3: etiquetas de baja cardinalidad. 30 ids distintos = una sola serie, no 30."""
    s = Sistema()
    async with asgi(s.negocios) as c:
        for i in range(1, 31):
            await c.get(f"/v1/negocios/{i}", headers=h(token()))
        texto = (await c.get("/metrics")).text
    assert 'ruta="/v1/negocios/{negocio_id}"' in texto
    assert "/v1/negocios/17" not in texto
    series = [l for l in texto.splitlines() if l.startswith("pc_peticiones_total")]
    assert len(series) == 1 and series[0].endswith(" 30") and 'clase="4xx"' in series[0]
    for prohibida in ("usuario", "sub=", "ip="):
        assert prohibida not in texto


async def test_las_metricas_exponen_el_estado_del_breaker():
    s = Sistema()
    async with asgi(s.bff) as c:
        texto = (await c.get("/metrics")).text
    assert 'pc_breaker_estado{servicio="bff-usuario",dependencia="negocios"} 0' in texto


async def test_la_ubicacion_no_se_guarda_ni_en_trazas_ni_en_logs(capsys):
    """RNF-14: ?lat=&lng= se usa para consultar y no queda en ningún atributo de span ni línea de log."""
    s, exp = _sistema_con_exportador()
    async with asgi(s.negocios) as c:
        await c.post("/v1/negocios", json=NEGOCIO, headers=h(token(sub="luna", scope=SCOPES_NEGOCIO)))
    exp.clear()
    async with asgi(s.bff) as c:
        r = await c.get("/v1/inicio", params={"lat": 4.6543, "lng": -74.0612}, headers=h(token()))
    assert r.status_code == 200 and len(r.json()["negocios"]) == 1  # la consulta SÍ usó la ubicación
    spans = exp.get_finished_spans()
    assert spans
    for sp in spans:
        for valor in sp.attributes.values():
            assert "4.6543" not in str(valor) and "74.0612" not in str(valor)
    assert "REDACTADO" in {str(v) for sp in spans for v in sp.attributes.values()}.__str__()
    salida = capsys.readouterr().out
    assert "4.6543" not in salida and "74.0612" not in salida


def test_sin_ubicacion_redacta_lat_y_lng():
    from nucleo.telemetria import sin_ubicacion
    assert sin_ubicacion("GET /v1/negocios?lat=4.65&lng=-74.06&radio_km=5") == \
        "GET /v1/negocios?lat=REDACTADO&lng=REDACTADO&radio_km=5"
