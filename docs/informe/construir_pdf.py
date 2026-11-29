"""Construye el PDF del Anexo B (máx. 12 páginas). Uso: python3 construir_pdf.py"""
import json
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (NextPageTemplate, BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
                                Table, TableStyle, Image, KeepTogether, PageBreak)
from PIL import Image as PILImage

AQUI = os.path.dirname(os.path.abspath(__file__))
DJ_LINUX = "/usr/share/fonts/truetype/dejavu/"
WIN_FONTS = r"C:\Windows\Fonts"
if os.path.exists(os.path.join(DJ_LINUX, "DejaVuSans.ttf")):
    pdfmetrics.registerFont(TTFont("DJ", DJ_LINUX + "DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("DJ-B", DJ_LINUX + "DejaVuSans-Bold.ttf"))
    pdfmetrics.registerFont(TTFont("DJ-I", DJ_LINUX + "DejaVuSans-Oblique.ttf"))
    pdfmetrics.registerFont(TTFont("DJ-BI", DJ_LINUX + "DejaVuSans-BoldOblique.ttf"))
else:
    pdfmetrics.registerFont(TTFont("DJ", os.path.join(WIN_FONTS, "segoeui.ttf")))
    pdfmetrics.registerFont(TTFont("DJ-B", os.path.join(WIN_FONTS, "segoeuib.ttf")))
    pdfmetrics.registerFont(TTFont("DJ-I", os.path.join(WIN_FONTS, "segoeuii.ttf")))
    pdfmetrics.registerFont(TTFont("DJ-BI", os.path.join(WIN_FONTS, "segoeuiz.ttf")))
pdfmetrics.registerFontFamily("DJ", normal="DJ", bold="DJ-B", italic="DJ-I", boldItalic="DJ-BI")

AZUL = colors.HexColor("#3B6AA0")
GRIS = colors.HexColor("#F1F4F8")

body = ParagraphStyle("body", fontName="DJ", fontSize=8.8, leading=12, alignment=TA_JUSTIFY, spaceAfter=3)
h1 = ParagraphStyle("h1", keepWithNext=1, fontName="DJ-B", fontSize=12, leading=15, textColor=AZUL, spaceBefore=7, spaceAfter=4)
h2 = ParagraphStyle("h2", keepWithNext=1, fontName="DJ-B", fontSize=9, leading=12, spaceBefore=4, spaceAfter=2)
cap = ParagraphStyle("cap", parent=body, fontName="DJ-I", fontSize=7.2, leading=9, alignment=0, textColor=colors.HexColor("#555555"))
cel = ParagraphStyle("cel", fontName="DJ", fontSize=7.5, leading=9.4)
celb = ParagraphStyle("celb", parent=cel, fontName="DJ-B", textColor=colors.white)
bul = ParagraphStyle("bul", parent=body, leftIndent=10, bulletIndent=2, spaceAfter=1.5, alignment=0)
titulo = ParagraphStyle("t", fontName="DJ-B", fontSize=17, leading=21, textColor=AZUL)
sub = ParagraphStyle("s", fontName="DJ", fontSize=8.5, leading=11.5, textColor=colors.HexColor("#444444"))

P = lambda t, s=body: Paragraph(t, s)
B = lambda t: Paragraph(t, bul, bulletText="•")


def tabla(filas, anchos, cab=True):
    data = []
    for i, f in enumerate(filas):
        data.append([Paragraph(str(c), celb if (cab and i == 0) else cel) for c in f])
    t = Table(data, colWidths=[a * cm for a in anchos], repeatRows=1 if cab else 0)
    est = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#B8C2CF")),
           ("VALIGN", (0, 0), (-1, -1), "TOP"),
           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
           ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if cab:
        est.append(("BACKGROUND", (0, 0), (-1, 0), AZUL))
        for r in range(2, len(filas), 2):
            est.append(("BACKGROUND", (0, r), (-1, r), GRIS))
    t.setStyle(TableStyle(est))
    return t


def img(nombre, ancho_max, alto_max, leyenda):
    ruta = os.path.join(AQUI, "..", nombre + ".png")
    w, h = PILImage.open(ruta).size
    esc = min(ancho_max * cm / w, alto_max * cm / h)
    im = Image(ruta, width=w * esc, height=h * esc)
    im.hAlign = "CENTER"
    return KeepTogether([im, P(f"<b>Figura.</b> {leyenda} <i>Fuente: docs/{nombre}.puml</i>", cap)])


def pie(canvas, doc):
    canvas.saveState()
    canvas.setFont("DJ", 7)
    canvas.setFillColor(colors.HexColor("#777777"))
    canvas.drawString(1.6 * cm, 0.9 * cm, "PetCare Connect · Documento técnico · Fundamentos de Arquitectura (1419)")
    canvas.drawRightString(canvas._pagesize[0] - 1.6 * cm, 0.9 * cm, f"Página {doc.page}")
    canvas.restoreState()


fmt = lambda n: f"{n:,.0f}".replace(",", ".")
dc = lambda x: str(x).replace(".", ",")

# ------------------------------------------------------------ cálculos (se recalculan al construir)
A = dict(usuarios=20_000, dau=0.20, busq=5, fichas=3, inicio=2, solic=0.2, over=0.10, pico=8,
         rps_rep=50, util=0.70, d=0.999, slo=0.995, dias=30)
dau = A["usuarios"] * A["dau"]
dia = dau * (A["busq"] + A["fichas"] + A["inicio"] + A["solic"]) * (1 + A["over"])
rps_p, rps_pk = dia / 86400, dia / 86400 * A["pico"]
import math
rep_c = math.ceil(rps_pk / (A["rps_rep"] * A["util"])); rep = rep_c + 1
d = A["d"]
disp_sin = d ** 4                       # edge, bff, negocios x1, db
disp_con = d ** 3 * (1 - (1 - d) ** 2)  # negocios x2
disp_crit_solic = disp_con * d ** 2     # si solicitudes+su db fueran críticas
mes_min = A["dias"] * 1440
pres_min = (1 - A["slo"]) * mes_min
pet_mes = dia * A["dias"]
pres_pet = (1 - A["slo"]) * pet_mes
# presupuesto de tiempo (valores de nucleo/config.py)
c_ms, l_ms, intentos, esp, propio, total = 150, 450, 2, 100, 100, 2000
peor = intentos * (c_ms + l_ms) + (intentos - 1) * esp   # 1300
assert peor == 1300 and peor + propio <= total
pc = lambda x: dc(f"{100 * x:.3f}" if x < 0.99999 else f"{100 * x:.4f}")

E = []
# ============================== 1. Portada y resumen
E += [P("PetCare Connect — Documento técnico", titulo),
      P("Segundo Parcial (35 %) · Fundamentos de Arquitectura (código 1419) · Politécnico Internacional, Bogotá<br/>"
        "Profesor: Edgar Humberto Angel Millán · Integrante: Darien Garcia Morales (grupo de una persona) · Entrega: 29 de noviembre de 2026<br/>Repositorio: https://github.com/IngeMoralesBy2007/Petcare-Connect", sub),
      Spacer(1, 4), P("1. Portada y resumen", h1),
      P("<b>Dominio.</b> PetCare Connect conecta a dueños de mascotas con negocios (veterinarias y tiendas). El usuario busca por cercanía, servicio o palabra "
        "clave y envía una <i>solicitud de contacto</i>; <b>el negocio</b> la atiende (ENVIADA → CONTACTADA → CERRADA). La app no agenda ni vende: intermedia."),
      P("<b>Sistema entregado.</b> Dos servicios core (<i>negocios</i>, con dos réplicas, y <i>solicitudes</i>), un BFF compuesto (<i>bff</i>), un borde Traefik v3 "
        "que es el único puerto publicado, una base PostgreSQL por servicio y un colector OpenTelemetry; en desarrollo, un emisor de JWT con JWKS. "
        "Python 3.13, FastAPI, Pydantic v2, httpx y Docker Compose v2."),
      P("<b>Resultados.</b> 101 pruebas en verde (97 sin PostgreSQL). Seis experimentos de caos medidos: la falla de una fuente <i>opcional</i> no produjo ningún error "
        "(400 de 400 respuestas 200, 227 de ellas degradadas y declaradas); la caída de la fuente <i>crítica</i> produjo 503 rápidos (p95 de 101 ms), pero revelaron un breaker "
        "demasiado lento, que se corrigió (la ventana pasó de 30 s a 10 s y el reposo de 15 s a 5 s; 10 s menos de errores). "
        "<b>Alcance:</b> App Android, notificaciones y publicaciones quedan como evolución futura.")]

# ============================== 2. Requerimientos
rnf = [["ID", "Requisito no funcional", "Métrica y umbral", "Cómo se verifica"],
       ["RNF-01", "Disponibilidad de la ruta crítica <i>/v1/inicio</i>", "SLO ≥ 99,5 % de respuestas no-5xx en 30 días", "Métrica RED en <i>/metrics</i>; cálculo §4"],
       ["RNF-02", "Latencia de lectura", "p95 < 500 ms en estado sano; cota dura 1.400 ms con fallas", "<i>scripts/carga.py</i>; experimento 4 (máx. 1.020 ms)"],
       ["RNF-03", "Degradación honesta", "Fuente opcional caída → 200 con <i>X-Degradado</i>; crítica caída → 503", "Experimentos 1 y 2; <i>test_semana3_bff</i>"],
       ["RNF-04", "Recuperación automática", "Sin reinicios manuales; breaker cierra ≤ 15 s tras volver la dependencia", "Experimentos 2b, 4 y 5"],
       ["RNF-05", "Una sola entrada", "1 puerto publicado (el edge); rate limit 20 req/s, ráfaga 40 → 429", "<i>docker compose config</i>"],
       ["RNF-06", "Autenticación y autorización", "100 % de endpoints de negocio exigen JWT RS256 y declaran scope", "<i>test_semana7_seguridad</i>"],
       ["RNF-07", "Sin secretos en el código", "0 secretos en el repositorio; variables obligatorias sin valor por defecto", "<i>test_semana2_configuracion</i> (escaneo)"],
       ["RNF-08", "Trazabilidad", "Todo log tiene <i>trace_id</i>; una traza cruza BFF → solicitudes → negocios", "Evidencias <i>traza-distribuida</i> y <i>log-con-trace-id</i>"],
       ["RNF-14", "Privacidad", "Teléfono enmascarado y ubicación ausente en logs y trazas (0 apariciones)", "<i>privacidad-logs.txt</i>; <i>test_semana6</i>"]]
clas = [["Componente", "Clasificación", "Justificación"],
        ["negocios (×2)", "<b>Core</b>", "Posee el catálogo; sin él no hay nada que buscar ni contactar."],
        ["solicitudes", "<b>Core</b>", "Posee el ciclo de contacto; depende de negocios para validar el destino."],
        ["bff (usuario)", "<b>Compuesto</b>", "Agrega negocios (crítica) y solicitudes (opcional) en paralelo; no tiene datos propios."],
        ["Contrato público", "<b>API</b> REST/JSON", "<i>/v1</i> estable; <i>/v0/inicio</i> deprecada con <i>Deprecation</i>, <i>Sunset</i> y <i>Link rel=successor-version</i>."],
        ["emisor, otel-collector, edge", "Soporte", "Infraestructura; el emisor es solo de desarrollo."]]
E += [P("2. Requerimientos", h1), P("Los requisitos funcionales completos están en el documento SRS (IEEE 830) del proyecto; aquí van los no funcionales que gobiernan el diseño.", body),
      tabla(rnf, [1.4, 4.6, 6.2, 5.4]), Spacer(1, 4), tabla(clas, [3.6, 2.8, 11.2])]

# ============================== 3. Arquitectura
rutas = [["Prefijo en el edge", "Destino", "Notas"],
         ["/auth/token", "emisor", "Solo desarrollo; sin autenticación previa"],
         ["/v1/negocios*", "negocios (×2, balanceo)", "Búsqueda y perfil; el edge saca réplicas caídas por <i>health check</i>"],
         ["/v1/inicio, /v1/solicitudes*", "bff", "El BFF reenvía las solicitudes a <i>solicitudes</i> con el token del usuario"],
         ["/v0/inicio", "bff", "Deprecada: responde con <i>Deprecation</i>, <i>Sunset</i> y <i>Link</i>"]]
E += [NextPageTemplate("ap"), PageBreak(), P("3. Arquitectura", h1),
      img("01-c4-contenedores", 26.2, 9.2, "C4 nivel 2. Solo el edge está expuesto; las dependencias críticas y opcionales están rotuladas."),
      P("<b>Secuencia de falla</b> (figura siguiente): si <i>solicitudes</i> cae, el BFF recibe el error o el breaker abierto, marca la fuente como degradada y responde 200 con "
        "los negocios; si cae <i>negocios</i>, responde 503 inmediato. Las rutas expuestas por el edge:"), tabla(rutas, [6.0, 6.0, 14.0]),
      PageBreak(),
      img("02-secuencia-falla", 26.0, 15.0, "Secuencia de falla del BFF: éxito, fuente opcional caída y fuente crítica caída."),
      NextPageTemplate("p"), PageBreak()]

# ============================== 4. Cálculos
E += [P("4. Cálculos", h1),
      P(f"<b>Supuestos (editables en <i>docs/informe/construir_pdf.py</i>).</b> {fmt(A['usuarios'])} usuarios registrados y 500 negocios (no los fijó el profesor), {int(A['dau']*100)} % activos por día, "
        f"por usuario activo {A['busq']} búsquedas, {A['fichas']} fichas y {A['inicio']} aperturas de inicio, {dc(A['solic'])} solicitudes; +{int(A['over']*100)} % de sobrecarga; pico = {A['pico']}× el promedio; "
        f"capacidad supuesta de {A['rps_rep']} req/s por réplica con 70 % de utilización objetivo (a validar con carga real); disponibilidad de cada componente {dc(A['d']*100)} %."),
      P(f"<b>Carga.</b> {fmt(dau)} usuarios activos × {dc(round(A['busq']+A['fichas']+A['inicio']+A['solic'],1))} peticiones × 1,1 = <b>{fmt(dia)} peticiones/día</b> → "
        f"{dc(round(rps_p,2))} req/s promedio y <b>{dc(round(rps_pk,1))} req/s en pico</b>. Réplicas por carga: techo({dc(round(rps_pk,1))} / {A['rps_rep']*A['util']:.0f}) = {rep_c}; con N+1 → <b>{rep}</b>. "
        f"Por eso <i>negocios</i> corre con 2 réplicas: no por rendimiento, sino para tolerar la caída de una."),
      P(f"<b>Disponibilidad compuesta de la ruta crítica</b> (/v1/inicio necesita edge, bff, negocios y db_negocios; <i>solicitudes</i> es opcional y no cuenta). Procedimiento: producto de las "
        f"disponibilidades en serie; la réplica doble vale 1 − (1 − A)² = {pc(1-(1-d)**2)} %. "
        f"Sin réplicas: A⁴ = <b>{pc(disp_sin)} %</b>. Con dos réplicas de negocios: A³ · (1 − (1−A)²) = <b>{pc(disp_con)} %</b>. "
        f"Si <i>solicitudes</i> y su base fueran críticas: {pc(disp_crit_solic)} %, por debajo del SLO. Conclusión: tratar <i>solicitudes</i> como opcional en el inicio es lo que permite prometer 99,5 %."),
      P(f"<b>Presupuesto de tiempo en cascada.</b> Invariante: el tiempo del padre ≥ peor caso de sus hijos + trabajo propio. El BFF llama a negocios con {intentos} intentos de "
        f"conexión {c_ms} ms + lectura {l_ms} ms y un descanso máximo de {esp} ms: {intentos}×({c_ms}+{l_ms}) + {esp} = <b>{peor} ms</b>; más {propio} ms de trabajo propio = {peor+propio} ms ≤ {total} ms de presupuesto total "
        f"(las dos fuentes corren en paralelo, cuenta la más lenta). En escritura: solicitudes→negocios 100+300 = 400 ms + 150 ms propios = <b>550 ms</b> ≤ 900 ms de lectura del BFF; "
        f"BFF→solicitudes 150+900 + 100 = <b>1.150 ms</b> ≤ {total} ms. Las tres igualdades están en <i>tests/test_presupuesto.py</i>."),
      P(f"<b>Presupuesto de error.</b> SLO {dc(A['slo']*100)} % en {A['dias']} días: {dc(round((1-A['slo'])*100,1))} % de {fmt(mes_min)} min = <b>{dc(round(pres_min))} min ({dc(round(pres_min/60,1))} h)</b>; "
        f"en peticiones: {fmt(pet_mes)} al mes × 0,5 % = <b>{fmt(pres_pet)} fallidas permitidas</b>. Referencia: la caída de 29 s del experimento 2 consumió 0,48 / {round(pres_min)} = "
        f"<b>{dc(round(100*0.483/pres_min,2))} %</b> del presupuesto mensual.")]

# ============================== 5. ADR
def adr(n, t, ctx, dec, alt, con):
    return [P(f"ADR-{n} · {t}", h2), tabla([["Contexto", ctx], ["Decisión", dec], ["Alternativas", alt], ["Consecuencias", con]], [2.3, 15.3], cab=False)]
E += [P("5. Decisiones de arquitectura (ADR)", h1)]
E += adr(1, "BFF compuesto con fuentes críticas y opcionales",
         "El inicio muestra negocios cercanos y las solicitudes del usuario; solo lo primero es indispensable.",
         "El BFF consulta ambas con <i>asyncio.gather</i>. Si cae la opcional responde 200 con <i>X-Degradado</i> y un campo explícito; si cae la crítica responde 503. Nunca inventa datos.",
         "Que el cliente llame a cada servicio (más viajes y lógica en el móvil); un servicio monolítico (sin aislar fallas).",
         "+ La disponibilidad de /v1/inicio no depende de solicitudes. − El BFF es un punto más en la ruta; se mitiga con 2 timeouts y breaker por dependencia.")
E += adr(2, "Reintentos solo en el BFF, solo GET, breaker por fuera",
         "Reintentar en cada capa multiplica la carga (tormenta de reintentos) y un POST reintentado puede duplicar una solicitud.",
         "Un único nivel de reintento (BFF), 2 intentos con retroceso exponencial y <i>jitter</i> completo (100–400 ms), solo ante errores de red o 502/503/504, nunca en POST. Composición <i>breaker(retry(llamada))</i>; los 4xx no abren el breaker.",
         "Reintentos en todos los servicios; sin reintentos; <i>service mesh</i>.",
         "+ Peor caso acotado y calculable (1.300 ms). − Una falla transitoria en una escritura se devuelve al cliente, que decide reintentar; el índice único parcial protege de duplicados.")
E += adr(3, "Traefik como único borde, sin gateway propio",
         "Hace falta un punto único de entrada con balanceo, rate limit y health checks de réplicas.",
         "Traefik v3 con proveedor Docker (<i>exposedByDefault=false</i>); solo el edge publica puerto. Los servicios se descubren por nombre DNS de Compose.",
         "Kong o NGINX (más peso de configuración); un gateway en FastAPI (otro servicio que mantener y fallar).",
         "+ Configuración por etiquetas y réplicas retiradas automáticamente (experimento 3: 1 error de 300). − Traefik no valida el JWT: cada servicio lo valida, por defensa en profundidad.")
E += adr(4, "Una base PostgreSQL por servicio y JWT RS256 por JWKS",
         "Los servicios deben poder fallar y evolucionar por separado; la autenticación no puede depender de un secreto compartido.",
         "<i>db_negocios</i> y <i>db_solicitudes</i> independientes (la verificación entre servicios va por API, no por SQL). JWT firmado con RS256, validado con <i>kid</i>/JWKS, algoritmo fijado en el servidor.",
         "Base compartida con esquemas; HS256 con secreto compartido.",
         "+ La caída de una base solo afecta a su servicio (experimento 5); sin riesgo de confusión de algoritmo (probado). − Sin consultas SQL entre servicios.")

# ============================== 6. Resiliencia y caos
res = [["Mecanismo", "Valor", "Justificación"],
       ["Timeout BFF → negocios", "conexión 150 ms / lectura 450 ms", "Una búsqueda sana responde en < 100 ms; 450 ms deja margen ×4 sin colgar al usuario"],
       ["Timeout solicitudes → negocios", "100 ms / 300 ms", "Salto interno de una consulta por clave; 550 ms de peor caso caben en los 900 ms del padre"],
       ["Reintentos", "2 intentos, base 100 ms, tope 400 ms, <i>jitter</i> completo", "Absorbe un parpadeo de una réplica sin duplicar la carga"],
       ["Breaker (por dependencia)", "ventana 10 s, muestra mín. 10, umbral 50 %, reposo 5 s, 2 pruebas", "Ajustado por el experimento 2: con 30 s/15 s tardaba 29 s en recuperar"],
       ["Presupuesto total", "2.000 ms", "Peor caso 1.300 + 100 propios = 1.400 ms"],
       ["Pool httpx", "un cliente por dependencia", "Aísla el agotamiento de conexiones (<i>bulkhead</i>)"]]
caos = [["#", "Falla inyectada (t = 8 → 22 s, 10 req/s)", "Hipótesis", "Resultado medido", "¿Se cumplió?"],
        ["1", "Se detiene <i>solicitudes</i> (opcional)", "100 % de 200; degradadas declaradas; p95 < 2 s", "400/400 en 200; 227 degradadas; p95 88 ms; breaker OPEN a los 16,0 s, CLOSED a los 32,1 s", "Sí"],
        ["2", "Se detienen las 2 réplicas de <i>negocios</i> (crítica)", "503 rápido y recuperación sola", "292 × 503, 108 × 200; p95 101 ms; último 503 en t = 37 s", "Parcial: recuperación lenta"],
        ["2b", "Igual, con breaker 10 s / 5 s", "Menos tiempo en 503", "200 × 503; último 503 en t = 27 s (10 s menos)", "Sí"],
        ["3", "Se detiene 1 réplica de <i>negocios</i>", "Errores ≤ 5 %", "299 × 200 y 1 × 502 (0,33 %); p95 9 ms", "Sí"],
        ["4", "Se congelan las 2 réplicas (<i>pause</i>)", "Ninguna petición > 1.300 ms", "Máx. 1.020 ms; p95 950 ms; breaker OPEN a los 16,0 s", "Sí"],
        ["5", "Se apaga la base de <i>negocios</i>", "<i>live</i> 200, <i>ready</i> 503, recupera sin reiniciar", "<i>ready</i> 503 y <i>live</i> 200; <i>solicitudes</i> siguió <i>ready</i>; /v1/inicio de nuevo en 200 a los 2,1 s sin reiniciar", "Sí"]]
E += [P("6. Resiliencia y caos", h1), tabla(res, [3.6, 5.0, 9.0]), Spacer(1, 4),
      P("<b>Entorno de medición.</b> Procesos reales (negocios ×2, solicitudes, bff, emisor), dos clústeres PostgreSQL y Traefik 3.6 real como edge, con <i>scripts/carga.py</i>. "
        "<b>No se ejecutó Docker Compose</b> en el entorno de preparación (sin acceso a Docker Hub); la configuración de Compose se validó con <i>docker compose config</i>. En contenedores, los arranques tardan algo más."),
      tabla(caos, [0.8, 3.9, 3.4, 7.2, 2.3]),
      P("<b>Hallazgo.</b> Con la ventana de 30 s, los éxitos previos seguían contando y el breaker tardó ~15 s de fallos en abrir, y 15 s más de reposo para volver a probar: el usuario vio 29 s de "
        "errores por una caída de 16 s, aunque cada error fue rápido (p95 101 ms). Se acortaron ventana y reposo (experimento 2b). Límite que se mantiene: con menos de 10 peticiones en la ventana el breaker no abre.")]

# ============================== 7. Observabilidad
slis = [["SLI", "Cómo se mide", "SLO"],
        ["Disponibilidad de /v1/inicio", "1 − (clase 5xx / total) de <i>pc_peticiones_total</i> por plantilla de ruta", "≥ 99,5 % en 30 días"],
        ["Latencia de /v1/inicio", "Histograma <i>pc_duracion_segundos</i>, p95", "< 500 ms"],
        ["Peticiones degradadas", "Cuenta de respuestas con <i>X-Degradado</i>", "< 5 % de las peticiones en 30 días"],
        ["Estado de dependencias", "Gauge <i>pc_breaker_estado</i> (0 cerrado, 1 semiabierto, 2 abierto)", "Alerta si vale 2 más de 1 min"]]
E += [P("7. Observabilidad", h1),
      P("<b>Dónde está el <i>trace_id</i>.</b> OpenTelemetry propaga <i>traceparent</i> (W3C) entre BFF, solicitudes y negocios. Cada línea de log es JSON con <i>trace_id</i> y <i>span_id</i> "
        "(<i>evidencias/log-con-trace-id.txt</i>), y la misma traza completa aparece en <i>traza-distribuida.txt</i> (tres servicios) y llega al colector por OTLP. Las métricas RED (tasa, errores, duración) salen en <i>/metrics</i> "
        "con etiquetas de baja cardinalidad: la plantilla de la ruta, nunca el <i>id</i> ni la URL real."),
      tabla(slis, [4.6, 8.2, 4.8]), Spacer(1, 3),
      P("<b>Protección de datos personales.</b> El teléfono se enmascara en los logs (<i>******4567</i>); la ubicación del usuario se redacta en el atributo <i>http.url</i> de las trazas "
        "(<i>lat=REDACTADO&amp;lng=REDACTADO</i>), se silencian los logs de acceso de uvicorn y de httpx, y hay una prueba que falla si reaparece. Resultado medido tras un recorrido completo: "
        "0 apariciones de coordenadas en los logs de los cuatro servicios (<i>evidencias/privacidad-logs.txt</i>).")]

# ============================== 8. Seguridad
mat = [["Endpoint", "Scope", "Rol", "Control de objeto", "Sin token / sin scope"],
       ["GET /v1/negocios, /v1/negocios/{id}", "negocios:leer", "usuario, negocio", "Público dentro del sistema", "401 / 403"],
       ["POST /v1/negocios", "negocios:escribir", "negocio", "El dueño sale del token, no del cuerpo", "401 / 403"],
       ["GET /v1/negocios/mios", "negocios:escribir", "negocio", "Solo los propios", "401 / 403"],
       ["PATCH /v1/negocios/{id}", "negocios:escribir", "negocio", "No es tuyo → 404", "401 / 403"],
       ["POST /v1/solicitudes", "solicitudes:escribir", "usuario", "El usuario sale del token; negocio inexistente → 404; duplicada → 409", "401 / 403"],
       ["GET /v1/solicitudes/mias, /{id}", "solicitudes:leer", "usuario", "Ajena → 404 (no 403)", "401 / 403"],
       ["GET /v1/solicitudes/recibidas", "solicitudes:atender", "negocio", "Solo las de sus negocios", "401 / 403"],
       ["PATCH /v1/solicitudes/{id}/estado", "solicitudes:atender", "negocio", "No es de tus negocios → 404; transición inválida → 409", "401 / 403"],
       ["/health/*, /metrics", "—", "—", "Sin datos de usuarios", "Públicos dentro de la red"]]
ow = [["Riesgo OWASP API 2023", "Cómo se manifestaría aquí", "Mitigación verificable"],
      ["<b>API1</b> · Autorización a nivel de objeto (BOLA)", "Un usuario consulta o edita la solicitud o el negocio de otro cambiando el id", "Propiedad comprobada en el servidor, 404 en vez de 403. <i>test_bola_el_usuario_b…</i> y <i>test_bola_en_negocios…</i>"],
      ["<b>API2</b> · Autenticación rota", "Token falsificado, vencido o firmado con HS256 usando la clave pública", "RS256 fijado en el servidor, <i>iss</i>, <i>aud</i>, <i>exp/nbf</i> con tolerancia de 30 s y claims obligatorios. <i>test_confusion_de_algoritmo_hs256…</i>, <i>test_token_invalido_es_401</i>"],
      ["<b>API3</b> · Asignación masiva de propiedades", "Cliente envía <i>usuario</i>, <i>estado</i> o <i>dueno</i> en el cuerpo", "Modelos Pydantic con <i>extra=\"forbid\"</i> y el dueño tomado del token"],
      ["<b>API4</b> · Consumo ilimitado de recursos", "Ráfagas o búsquedas con radios y límites enormes", "Rate limit en el edge (20 req/s, ráfaga 40 → 429), <i>limite</i> ≤ 50 y <i>radio_km</i> ≤ 50 validados, timeouts y breaker"]]
E += [KeepTogether([P("8. Seguridad", h1),
      P("<b>Matriz de permisos.</b> Roles de ejemplo: <i>usuario</i> = negocios:leer, solicitudes:leer, solicitudes:escribir; <i>negocio</i> = negocios:leer, negocios:escribir, solicitudes:atender.", body),
      tabla(mat, [4.6, 2.9, 2.3, 5.6, 2.2])]), Spacer(1, 4), tabla(ow, [3.8, 5.0, 8.8])]

# ============================== 9. Reproducción
E += [P("9. Reproducción", h1),
      B("Requisitos: Docker con Compose v2, Python 3.13 (para las pruebas) y <i>curl</i>."),
      B("<font face='DJ-B'>cp .env.example .env</font> y cambiar las claves de desarrollo (el <i>.env</i> está en <i>.gitignore</i>)."),
      B("<font face='DJ-B'>docker compose up -d --build</font> y luego <font face='DJ-B'>docker compose ps</font>: todos los servicios en <i>healthy</i>."),
      B("<font face='DJ-B'>scripts/demo.sh</font>: 401 sin token, búsqueda por cercanía, balanceo entre réplicas (<i>X-Instancia</i>), creación, 409, 404 anti-BOLA, estados y <i>Deprecation</i>."),
      B("<font face='DJ-B'>python3 -m venv .venv &amp;&amp; . .venv/bin/activate &amp;&amp; pip install -r requirements.txt &amp;&amp; python -m pytest -q</font>: 101 pruebas (97 sin PostgreSQL)."),
      B("Caos: <font face='DJ-B'>docker compose stop solicitudes</font> (o <i>stop negocios</i>, <i>pause negocios</i>, <i>stop db_negocios</i>) mientras corre <font face='DJ-B'>python scripts/carga.py --help</font>."),
      B("Apagar: <font face='DJ-B'>docker compose down -v</font>. Mapa de requisitos y límites conocidos: <i>README.md</i>.")]

# ============================== 10. Declaración
E += [PageBreak(), P("10. Declaración de uso de herramientas", h1),
      P("<b>Herramientas de IA.</b> Claude (Anthropic) en modo agente se usó para generar y revisar el código base, las pruebas, los scripts de carga y de caos, los diagramas PlantUML y el borrador inicial del informe. Antigravity (Google DeepMind) se usó para auditar el cumplimiento frente a la rúbrica, corregir la maquetación del PDF y reforzar las validaciones finales."),
      P("<b>Decisiones propias.</b> Definí el dominio, el alcance y los requisitos funcionales. La arquitectura, los valores de resiliencia y las pruebas fueron propuestos por la herramienta; los valores se midieron "
        "en los experimentos de §6 y uno se corrigió con ese resultado."),
      P("<b>Verificación propia.</b> Las mediciones iniciales se hicieron en un laboratorio con procesos reales y Traefik real, sin Docker. Después repetí <i>docker compose up</i>, <i>docker compose ps</i>, <i>python -m pytest -q</i> y el recorrido de la API en mi equipo (<i>evidencias/pytest-mi-maquina.txt</i>, <i>docker-compose-ps.txt</i>, <i>demo-mi-maquina.txt</i>)."),
      P("<b>Compromiso.</b> Revisé el código y puedo explicar y modificar cada parte en la sustentación individual. Declaro que lo anterior es completo y veraz."),
      Spacer(1, 24), P("Firma: <u>Darien Garcia Morales</u> &nbsp;&nbsp; Nombre: Darien Garcia Morales &nbsp;&nbsp; C.C.: 1044629517 &nbsp;&nbsp; Fecha: 29/11/2026", body)]

# ------------------------------------------------------------ documento
salida = os.path.join(AQUI, "..", "PetCare_Connect_Documento_Tecnico.pdf")
doc = BaseDocTemplate(salida, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.4 * cm, bottomMargin=1.6 * cm,
                      title="PetCare Connect — Documento técnico", author="Darien Garcia Morales")
from reportlab.lib.pagesizes import landscape
LA = landscape(A4)
doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")], onPage=pie),
                      PageTemplate(id="ap", pagesize=LA, frames=[Frame(1.6 * cm, 1.6 * cm, LA[0] - 3.2 * cm, LA[1] - 3.0 * cm, id="g")], onPage=pie)])
doc.build(E)
print("PDF:", salida)
