"""D1–D4 — Timeouts, retry con jitter, breaker de tres estados y fallback honesto."""
import httpx
import pytest

from nucleo.resiliencia import Breaker, CircuitoAbierto, cliente_http, con_fallback, con_reintento, es_transitorio


def err(codigo):
    return httpx.HTTPStatusError(str(codigo), request=httpx.Request("GET", "http://x"), response=httpx.Response(codigo))


def test_cliente_por_dependencia_con_timeouts_y_pool_propios():
    a = cliente_http("http://a.test", 150, 450)
    b = cliente_http("http://b.test", 100, 300)
    assert a is not b and a.timeout.connect == 0.15 and a.timeout.read == 0.45
    assert b.timeout.connect == 0.1 and b.timeout.read == 0.3
    assert a.timeout.read is not None  # nunca timeout=None


async def test_reintento_con_jitter_acotado_por_el_tope():
    esperas, n = [], {"i": 0}

    async def dormir(s):
        esperas.append(s)

    async def f():
        n["i"] += 1
        if n["i"] < 3:
            raise httpx.ConnectError("x")
        return "ok"

    assert await con_reintento(f, intentos=3, base_s=0.1, tope_s=0.15, dormir=dormir) == "ok"
    assert len(esperas) == 2 and 0 <= esperas[0] <= 0.1 and 0 <= esperas[1] <= 0.15  # tope respetado


@pytest.mark.parametrize("codigo", [400, 401, 403, 404, 409, 422])
async def test_un_4xx_no_se_reintenta(codigo):
    n = {"i": 0}

    async def f():
        n["i"] += 1
        raise err(codigo)

    with pytest.raises(httpx.HTTPStatusError):
        await con_reintento(f, intentos=3)
    assert n["i"] == 1


@pytest.mark.parametrize("codigo", [502, 503, 504])
async def test_un_5xx_transitorio_si_se_reintenta(codigo):
    n = {"i": 0}

    async def dormir(_):
        pass

    async def f():
        n["i"] += 1
        raise err(codigo)

    with pytest.raises(httpx.HTTPStatusError):
        await con_reintento(f, intentos=3, dormir=dormir)
    assert n["i"] == 3 and es_transitorio(err(codigo)) and not es_transitorio(err(500))


async def test_breaker_abre_semiabre_y_cierra_con_reloj_simulado():
    t = {"v": 0.0}
    b = Breaker("dep", minimo=4, reposo_s=10, pruebas=2, reloj=lambda: t["v"])

    async def mal():
        raise httpx.ConnectError("x")

    async def bien():
        return 1

    for _ in range(4):
        with pytest.raises(httpx.ConnectError):
            await b.llamar(mal)
    assert b.estado == "OPEN"
    with pytest.raises(CircuitoAbierto):
        await b.llamar(bien)  # falla rápido, sin llamar a la dependencia
    t["v"] = 11.0
    await b.llamar(bien)
    assert b.estado == "HALF_OPEN"
    await b.llamar(bien)
    assert b.estado == "CLOSED"


async def test_un_fallo_en_semiabierto_reabre_de_inmediato():
    t = {"v": 0.0}
    b = Breaker("dep", minimo=2, reposo_s=5, reloj=lambda: t["v"])

    async def mal():
        raise httpx.ConnectError("x")

    for _ in range(2):
        with pytest.raises(httpx.ConnectError):
            await b.llamar(mal)
    t["v"] = 6.0
    with pytest.raises(httpx.ConnectError):
        await b.llamar(mal)
    assert b.estado == "OPEN"


async def test_el_breaker_exige_muestra_minima_antes_de_abrir():
    b = Breaker("dep", minimo=10)

    async def mal():
        raise httpx.ConnectError("x")

    for _ in range(9):
        with pytest.raises(httpx.ConnectError):
            await b.llamar(mal)
    assert b.estado == "CLOSED"  # 9 fallos < muestra mínima de 10


async def test_un_4xx_no_abre_el_circuito():
    b = Breaker("dep", minimo=2)

    async def c404():
        raise err(404)

    for _ in range(6):
        with pytest.raises(httpx.HTTPStatusError):
            await b.llamar(c404)
    assert b.estado == "CLOSED"


async def test_composicion_breaker_de_retry_cuenta_una_operacion_no_cada_intento():
    b = Breaker("dep", minimo=3)
    n = {"i": 0}

    async def dormir(_):
        pass

    async def mal():
        n["i"] += 1
        raise httpx.ConnectError("x")

    with pytest.raises(httpx.ConnectError):
        await b.llamar(lambda: con_reintento(mal, intentos=2, dormir=dormir))
    assert n["i"] == 2 and len(b._eventos) == 1  # 2 intentos = 1 evento para el breaker


async def test_fallback_declara_la_ausencia_y_no_inventa_datos():
    async def f():
        raise httpx.ConnectError("x")

    r = await con_fallback(f, lambda e: {"disponible": False, "motivo": type(e).__name__})
    assert r == {"disponible": False, "motivo": "ConnectError"}


async def test_fallback_no_traga_errores_de_programacion():
    async def f():
        raise KeyError("bug")

    with pytest.raises(KeyError):
        await con_fallback(f, lambda e: {})
