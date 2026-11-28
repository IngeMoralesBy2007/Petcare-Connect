"""E1/E2 — Logs JSON con trace_id y span_id + trazas OpenTelemetry con propagación W3C.

E1: cada línea de log es un JSON con el trace_id de la traza activa (de ahí se salta del log
    a la traza) y con los datos personales ENMASCARADOS.
E2: FastAPIInstrumentor crea el span del servidor y lee `traceparent`; el cliente httpx
    instrumentado lo escribe en las llamadas salientes: una traza cruza los servicios.
"""

from __future__ import annotations

import json
import logging
import re
import sys

import httpx
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TELEFONO = re.compile(r"(?<!\d)\+?\d[\d\s-]{6,}\d(?!\d)")


UBICACION = re.compile(r"\b(lat|lng)=[^&\s\"]*")


def sin_ubicacion(texto: str) -> str:
    """RNF-14: la ubicación del dispositivo se usa para consultar y NO se guarda (ni en logs ni en trazas)."""
    return UBICACION.sub(r"\1=REDACTADO", texto)


def enmascarar(texto: str) -> str:
    """Datos personales fuera de los logs: correo -> j***@dominio, teléfono -> ******1234."""
    texto = EMAIL.sub(lambda m: m.group(0)[0] + "***@" + m.group(0).split("@", 1)[1], texto)
    return TELEFONO.sub(lambda m: "******" + re.sub(r"\D", "", m.group(0))[-4:], texto)


class FormatoJson(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        return json.dumps(
            {
                "nivel": r.levelname,
                "msg": sin_ubicacion(enmascarar(r.getMessage())),
                "logger": r.name,
                "trace_id": format(ctx.trace_id, "032x") if ctx.is_valid else None,
                "span_id": format(ctx.span_id, "016x") if ctx.is_valid else None,
            },
            ensure_ascii=False,
        )


def configurar_logs() -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(FormatoJson())
    raiz = logging.getLogger()
    raiz.handlers[:] = [h]
    raiz.setLevel(logging.INFO)
    # httpx registra la URL completa (con ?lat=&lng=) en cada petición: se silencia.
    for ruidoso in ("httpx", "httpcore"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)


def instrumentar(
    app, servicio: str, exportador=None, consola: bool = False
) -> TracerProvider:
    """Instrumenta la app FastAPI. El exportador OTLP se activa solo si hay
    OTEL_EXPORTER_OTLP_ENDPOINT (variable estándar de OpenTelemetry)."""
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    prov = TracerProvider(resource=Resource.create({"service.name": servicio}))
    if exportador is None:
        import os

        if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

            exportador = OTLPSpanExporter()
    if exportador is not None:
        prov.add_span_processor(BatchSpanProcessor(exportador))
    if consola:
        prov.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter(out=sys.stdout, formatter=lambda s: s.to_json(indent=None) + "\n")))
    def _hook_servidor(span, scope) -> None:  # noqa: ANN001
        url = getattr(span, "attributes", {}).get("http.url")
        if span is not None and span.is_recording() and url:
            span.set_attribute("http.url", sin_ubicacion(str(url)))

    FastAPIInstrumentor.instrument_app(
        app, tracer_provider=prov, excluded_urls="health/.*,metrics", server_request_hook=_hook_servidor
    )
    app.state.proveedor_trazas = prov  # las pruebas le añaden un exportador en memoria
    return prov


def instrumentar_cliente(cliente: httpx.AsyncClient, prov: TracerProvider) -> httpx.AsyncClient:
    """Inyecta `traceparent` en las llamadas salientes de ESTE cliente."""
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    async def _hook_cliente(span, request) -> None:  # noqa: ANN001
        # Para un AsyncClient el hook debe ser `async`; si no, la instrumentación no lo llama.
        if span is not None and span.is_recording():
            span.set_attribute("http.url", sin_ubicacion(str(request.url)))

    HTTPXClientInstrumentor.instrument_client(cliente, tracer_provider=prov, request_hook=_hook_cliente)
    return cliente
