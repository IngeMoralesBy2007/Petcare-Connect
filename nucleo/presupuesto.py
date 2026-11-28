"""A4/D1 — Presupuesto de tiempo por salto.

Invariante: el tiempo del padre >= suma del peor caso de sus hijos (+ su trabajo propio).
Si no se cumple, el padre se rinde ANTES de que el hijo termine y el hijo trabaja en vano.
"""


def peor_caso_ms(
    conexion_ms: int,
    lectura_ms: int,
    intentos: int = 1,
    espera_maxima_ms: int = 0,
) -> int:
    """Peor caso de una llamada: cada intento agota conexión + lectura y, entre intentos,
    se espera como máximo `espera_maxima_ms` (el tope del jitter)."""
    return intentos * (conexion_ms + lectura_ms) + max(intentos - 1, 0) * espera_maxima_ms


def espera_total_maxima_ms(intentos: int, base_ms: int, tope_ms: int) -> int:
    """Suma del tope del jitter en los `intentos - 1` descansos: min(tope, base·2^n)."""
    return sum(min(tope_ms, base_ms * 2**n) for n in range(max(intentos - 1, 0)))
