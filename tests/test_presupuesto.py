"""A4/D1 — Presupuesto de tiempo: el padre cubre el peor caso de sus hijos."""
from nucleo.config import AjustesBff, AjustesSolicitudes
from nucleo.presupuesto import espera_total_maxima_ms, peor_caso_ms


def test_lectura_del_bff_cabe_en_el_presupuesto_total():
    c = AjustesBff(_env_file=None)
    espera = espera_total_maxima_ms(c.reintentos_intentos, c.reintentos_base_ms, c.reintentos_tope_ms)
    negocios = peor_caso_ms(c.negocios_conexion_ms, c.negocios_lectura_ms, c.reintentos_intentos, espera)
    solicitudes = peor_caso_ms(c.solicitudes_conexion_ms, c.solicitudes_lectura_ms, c.reintentos_intentos, espera)
    # gather: las fuentes corren en paralelo, así que cuenta la más lenta, no la suma.
    assert max(negocios, solicitudes) + c.trabajo_propio_ms <= c.presupuesto_total_ms
    assert (negocios, solicitudes) == (1300, 1300)  # coincide con la tabla del documento técnico


def test_escritura_del_bff_cabe_en_el_presupuesto_total():
    c = AjustesBff(_env_file=None)
    peor = peor_caso_ms(c.solicitudes_conexion_ms, c.solicitudes_escritura_lectura_ms) + c.trabajo_propio_ms
    assert peor == 1150 and peor <= c.presupuesto_total_ms


def test_el_timeout_de_lectura_del_bff_cubre_el_trabajo_del_hijo_en_escritura():
    """Si el BFF se rinde antes que solicitudes, solicitudes trabaja para nadie."""
    b, s = AjustesBff(_env_file=None), AjustesSolicitudes(_env_file=None)
    hijo = peor_caso_ms(s.negocios_conexion_ms, s.negocios_lectura_ms) + s.trabajo_propio_ms  # 400 + 150
    assert hijo == 550 and hijo <= b.solicitudes_escritura_lectura_ms


def test_el_timeout_de_lectura_del_bff_cubre_el_trabajo_del_hijo_en_lectura():
    b, s = AjustesBff(_env_file=None), AjustesSolicitudes(_env_file=None)
    assert s.trabajo_propio_ms <= b.solicitudes_lectura_ms  # GET /mias solo consulta su base


def test_el_jitter_acumulado_respeta_el_tope():
    assert espera_total_maxima_ms(2, 100, 400) == 100
    assert espera_total_maxima_ms(4, 100, 250) == 100 + 200 + 250
