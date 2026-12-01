"""Construye el PDF técnico del Parcial Final (Anexo B, máx. 15 páginas).
Uso: python docs/informe/construir_pdf.py
"""
import os
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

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

AZUL = colors.HexColor("#1F5A96")
GRIS = colors.HexColor("#F1F4F8")

body = ParagraphStyle("body", fontName="DJ", fontSize=8.6, leading=11.6, alignment=TA_JUSTIFY, spaceAfter=3)
h1 = ParagraphStyle("h1", keepWithNext=1, fontName="DJ-B", fontSize=11.5, leading=14, textColor=AZUL, spaceBefore=6, spaceAfter=3)
h2 = ParagraphStyle("h2", keepWithNext=1, fontName="DJ-B", fontSize=9, leading=11.5, spaceBefore=4, spaceAfter=2)
cap = ParagraphStyle("cap", parent=body, fontName="DJ-I", fontSize=7.2, leading=9, alignment=0, textColor=colors.HexColor("#555555"))
cel = ParagraphStyle("cel", fontName="DJ", fontSize=7.4, leading=9.2)
celb = ParagraphStyle("celb", parent=cel, fontName="DJ-B", textColor=colors.white)
bul = ParagraphStyle("bul", parent=body, leftIndent=10, bulletIndent=2, spaceAfter=1.5, alignment=0)
titulo = ParagraphStyle("t", fontName="DJ-B", fontSize=16.5, leading=20, textColor=AZUL)
sub = ParagraphStyle("s", fontName="DJ", fontSize=8.3, leading=11, textColor=colors.HexColor("#444444"))

P = lambda t, s=body: Paragraph(t, s)
B = lambda t: Paragraph(t, bul, bulletText="•")


def tabla(filas, anchos, cab=True):
    data = [[Paragraph(str(c), celb if (cab and i == 0) else cel) for c in f] for i, f in enumerate(filas)]
    t = Table(data, colWidths=[a * cm for a in anchos], repeatRows=1 if cab else 0)
    est = [
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#B8C2CF")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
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
    canvas.drawString(1.6 * cm, 0.9 * cm, "PetCare Connect · Parcial Final · Fundamentos de Arquitectura (1419)")
    canvas.drawRightString(canvas._pagesize[0] - 1.6 * cm, 0.9 * cm, f"Página {doc.page}")
    canvas.restoreState()


E = []

# ============================== 1. Resumen
E += [
    P("PetCare Connect — Documento Técnico de Producción", titulo),
    P(
        "Parcial Final (50 %) · Fundamentos de Arquitectura (código 1419) · Politécnico Internacional I.E.S.<br/>"
        "Docente: Edgar Humberto Angel Millán · Integrante: Darien Garcia Morales (C.C. 1044629517) · Entrega: 7 de diciembre de 2026<br/>"
        "Repositorio: https://github.com/IngeMoralesBy2007/Petcare-Connect (etiqueta <i>entrega-final</i>)",
        sub,
    ),
    Spacer(1, 3),
    P("1. Resumen", h1),
    P(
        "<b>Dominio.</b> PetCare Connect conecta a dueños de mascotas con veterinarias y tiendas cercanas. Desde la aplicación web servida "
        "por el BFF, el usuario obtiene la ubicación GPS de su dispositivo (o busca una zona/dirección), filtra negocios por radio en kilómetros, "
        "servicio o palabra clave y envía solicitudes de contacto (<i>ENVIADA → CONTACTADA → CERRADA</i>)."
    ),
    P(
        "<b>Evolución a la nube (Parcial Final).</b> El sistema mantiene sus dos servicios core (<i>negocios</i> y <i>solicitudes</i>) y su servicio "
        "compuesto (<i>bff</i>), desplegados en <b>Render</b> (plan gratuito, HTTPS) con dos proyectos independientes de <b>PostgreSQL 17 gestionado en Neon</b>. "
        "El BFF actúa como único punto de entrada para el cliente web (mapa Leaflet + <i>navigator.geolocation</i> + geocodificación con Nominatim OSM o HERE API) "
        "y adapta sus <i>timeouts</i> al arranque en frío de Render (~60 s) y al reposo de Neon (5 min)."
    ),
    P(
        "<b>URLs públicas en Render (verificadas por HTTPS).</b> BFF / Web UI: <i>https://pc-bff.onrender.com</i> · "
        "Core negocios: <i>https://pc-negocios.onrender.com</i> · Core solicitudes: <i>https://pc-solicitudes.onrender.com</i>."
    ),
]

# ============================== 2. Arquitectura final
clas = [
    ["Servicio", "Clasificación", "Responsabilidad y razón", "Rutas principales"],
    ["pc-bff", "<b>Compuesto (BFF + Web)</b>", "Único punto de entrada del cliente; sirve la UI (/), geocodifica zonas y agrega negocios (crítica) + solicitudes (opcional) en paralelo.", "/, /v1/inicio, /v1/negocios*, /v1/solicitudes*, /v1/geocodificar, /v0/inicio"],
    ["pc-negocios", "<b>Core</b>", "Dueño único del catálogo geoespacial (Haversine + tsvector). Exige JWT RS256.", "/v1/negocios, /v1/negocios/mios, /v1/negocios/{id}, /health/*"],
    ["pc-solicitudes", "<b>Core</b>", "Dueño único del ciclo de contacto. Verifica existencia/propiedad de negocios por API (token relay).", "/v1/solicitudes*, /health/*"],
]
E += [
    P("2. Arquitectura final y versionado", h1),
    P(
        "El cliente web solo conoce la URL del BFF (requisito C1). Todas las rutas de negocio están versionadas en <i>/v1</i>; "
        "la ruta heredada <i>/v0/inicio</i> declara retiro mediante <i>Deprecation: true</i>, <i>Sunset</i> y <i>Link: &lt;/v1/inicio&gt;; rel=\"successor-version\"</i>."
    ),
    tabla(clas, [2.7, 3.2, 6.7, 5.0]),
    Spacer(1, 4),
    img("01-c4-contenedores", 17.4, 9.2, "C4 nivel 2 actualizado: BFF con Web UI + geocodificador, servicios core en Render y bases independientes en Neon."),
]

# ============================== 3. Diagrama de despliegue
env_tbl = [
    ["Servicio (Render)", "Variables de entorno requeridas (sin valores en el repo)", "Health Check"],
    ["pc-negocios", "PC_ENTORNO=prod, PC_BASE_DATOS_URL (Neon 1), PC_JWT_PUBLIC_KEY, PC_JWT_ISSUER, PC_JWT_AUDIENCE", "/health/ready"],
    ["pc-solicitudes", "PC_ENTORNO=prod, PC_BASE_DATOS_URL (Neon 2), PC_URL_NEGOCIOS, PC_JWT_PUBLIC_KEY, PC_NEGOCIOS_CONEXION_MS=15000, PC_NEGOCIOS_LECTURA_MS=60000", "/health/ready"],
    ["pc-bff", "PC_ENTORNO=prod, PC_URL_NEGOCIOS, PC_URL_SOLICITUDES, PC_JWT_PUBLIC_KEY, PC_GEOCODER_URL, PC_HERE_API_KEY (opc.), timeouts 15s/60s/90s/180s", "/health/live"],
]
E += [
    PageBreak(),
    P("3. Diagrama de despliegue y variables de entorno", h1),
    img("05-despliegue-nube", 17.4, 12.6, "Despliegue en Render (3 servicios Web Free en Virginia) y Neon (2 proyectos PostgreSQL independientes)."),
    Spacer(1, 4),
    tabla(env_tbl, [2.8, 12.0, 2.8]),
]

# ============================== 4. Modelo de datos
E += [
    PageBreak(),
    P("4. Modelo de datos y persistencia (Neon PostgreSQL)", h1),
    img("06-modelo-datos", 17.4, 11.0, "Esquema relacional separado por servicio core; la relación entre solicitudes y negocios es lógica vía API."),
    Spacer(1, 3),
    B("<b>Aislamiento real:</b> cada servicio core posee su propio proyecto en Neon y sus propias credenciales. No existen claves foráneas SQL entre bases."),
    B("<b>Índices y restricciones:</b> <i>negocios</i> indexa <i>dueno</i>, <i>(lat, lng) WHERE visible</i> y <i>GIN(busqueda)</i> (<i>tsvector('spanish', unaccent(...))</i>). <i>solicitudes</i> garantiza anti-spam con índice único parcial <i>ux_solicitud_enviada (usuario, negocio_id) WHERE estado='ENVIADA'</i> (HTTP 409 en duplicados) y <i>CHECK</i> de estados válidos."),
    B("<b>Tolerancia a base dormida (Neon):</b> <i>nucleo/datos.py</i> normaliza <i>?sslmode=require&amp;channel_binding=require</i> a <i>ssl=True</i> para <i>asyncpg</i>, usa <i>timeout=30 s</i>, recicla conexiones a los <i>240 s</i> (antes del reposo de 5 min) y reinicia el pool automáticamente si una conexión muere."),
]

# ============================== 5. Resiliencia
res_tbl = [
    ["Parámetro", "Local (Docker)", "Producción (Render Free)", "Justificación"],
    ["Timeout conexión / lectura (BFF)", "150 ms / 450 ms", "15.000 ms / 60.000 ms", "Un servicio dormido en Render tarda ~45–60 s en despertar en el primer request."],
    ["Lectura escritura / presupuesto", "900 ms / 2.000 ms", "90.000 ms / 180.000 ms", "Mantiene la invariante: 2×(15+60) + 0,1 + 0,1 = 150,2 s ≤ 180 s."],
    ["Retry con jitter", "2 intentos GET BFF", "2 intentos GET BFF", "Solo en fallos transitorios (red, 502/503/504); nunca en 4xx ni en POST."],
    ["Circuit Breaker + Fallback", "ventana 10 s, mín. 10", "ventana 10 s, mín. 10", "Cubre negocios, solicitudes y geocoder; nunca inventa datos en degradación."],
]
E += [
    PageBreak(),
    P("5. Resiliencia en producción y caos", h1),
    tabla(res_tbl, [4.2, 2.8, 3.6, 7.0]),
    Spacer(1, 4),
    P(
        "<b>Prueba de caos y degradación (verificada en Render el 30/11/2026):</b> al suspender <i>pc-solicitudes</i> en el panel de Render, el BFF detectó "
        "el fallo en <i>asyncio.gather</i>, activó el fallback honesto en <i>/v1/inicio</i> y respondió <b>HTTP 200</b> con cabecera <i>X-Degradado: solicitudes</i> "
        "y <i>mis_solicitudes: null</i>, manteniendo visibles los 5 locales cercanos en el mapa. Al reanudar <i>pc-solicitudes</i>, <i>/health/ready</i> volvió a 200 "
        "sin pérdida de datos en Neon. Si falla <i>pc-negocios</i> (fuente crítica), responde <b>HTTP 503</b> rápido."
    ),
]

# ============================== 6. Seguridad
ow_tbl = [
    ["Riesgo OWASP API 2023", "Amenaza en entorno público Render", "Mitigación implementada y verificada"],
    ["<b>API1 · BOLA</b>", "Alterar <i>negocio_id</i> o <i>solicitud_id</i> para leer/editar datos ajenos", "Propiedad validada contra <i>yo.sub</i> en servidor; devuelve 404 (no 403) para no filtrar existencia."],
    ["<b>API2 · Autenticación rota</b>", "Servicios core expuestos por HTTPS en Render reciben tokens manipulados (<i>alg:none</i>, <i>HS256</i>, <i>aud</i> multi-audiencia, <i>iss</i> con prefijo/slash/caso distinto)", "Validación estricta RFC 7519/8725 en los 3 servicios: RS256 fijo, <i>kid</i> y <i>typ</i> (<i>JWT</i>/<i>at+jwt</i>), banderas explícitas + <i>strict_aud=True</i>, comparación exacta en tiempo constante de <i>iss</i> y <i>aud</i> (audiencia única), <i>exp</i>/<i>nbf</i> (leeway 30 s), config HTTPS obligatoria en <i>prod</i> y log de auditoría sin exponer el JWT."],
    ["<b>API3 · Mass Assignment</b>", "Enviar <i>dueno</i>, <i>usuario</i> o <i>estado</i> en el JSON", "Pydantic con <i>extra=\"forbid\"</i>; el dueño siempre sale del token JWT (<i>sub</i> no vacío)."],
    ["<b>API4 · Consumo ilimitado</b>", "Consultas con radios o límites extremos", "Límites validados (<i>radio_km ≤ 50</i>, <i>limite ≤ 50</i>), timeouts acotados y pools separados por dependencia."],
]
E += [
    P("6. Seguridad en producción", h1),
    P(
        "Como en el plan gratuito de Render los servicios core también tienen URL HTTPS pública, tanto el BFF como <i>negocios</i> y <i>solicitudes</i> "
        "validan el JWT de forma independiente en cada endpoint de negocio usando la clave pública PEM en <i>PC_JWT_PUBLIC_KEY</i> (clave privada "
        "resguardada fuera de Git en <i>.claves/</i>). La validación de <i>aud</i> e <i>iss</i> está reforzada en arranque (<i>nucleo/config.py</i> "
        "impide valores vacíos, comodines o emisores sin HTTPS en <i>prod</i>) y en tiempo de ejecución (<i>nucleo/seguridad.py</i> aplica "
        "<i>strict_aud=True</i> para rechazar tokens multi-audiencia y verifica coincidencia exacta en tiempo constante de <i>iss</i> y <i>aud</i>). "
        "El BFF retransmite el token (<i>token relay</i>) hacia los servicios core."
    ),
    tabla(ow_tbl, [3.6, 5.4, 8.6]),
]

# ============================== 7. Observabilidad y SLI/SLO
sli_tbl = [
    ["SLI", "Medición (Prometheus / logs)", "SLO objetivo", "Error Budget (30 d)", "Dato medido (evidencias)"],
    ["Disponibilidad lectura (<i>/v1/inicio</i>, <i>/v1/negocios</i>)", "1 − (5xx / total) en <i>pc_peticiones_total</i>", "≥ 99,5 % (ventana móvil 30 d)", "0,5 % = 216 min/mes (3 h 36 min)", "100 % sano; 400/400 (200) sin <i>solicitudes</i>; 99,67 % con caída de 1 réplica"],
    ["Latencia lectura (estado caliente)", "Histograma <i>pc_duracion_segundos</i> (cubo <i>le=\"0.5\"</i>)", "p95 &lt; 500 ms (caliente)", "≤ 5 % de lecturas &gt; 500 ms", "p95 = 88 ms a 10 req/s (caos #1); máx. 1.020 ms con pausa SIGSTOP (caos #4)"],
    ["Escritura (<i>POST /v1/solicitudes</i>)", "1 − (5xx / total) y cubo <i>le=\"1.0\"</i>", "≥ 99,0 % y p95 &lt; 800 ms (caliente)", "1,0 % = 432 min/mes (7 h 12 min)", "201 validado en Neon; 409 anti-duplicado; timeout escritura 900 ms local"],
    ["Correlación y privacidad (RNF-14)", "JSON con <i>trace_id</i>/<i>span_id</i> y 0 % PII en logs/trazas", "100 % cumplimiento", "0 % (tolerancia cero)", "Log real Render: <i>trace_id ec1414cc...</i>, <i>tel ******4567</i>, GPS redactado"],
]
E += [
    PageBreak(),
    P("7. Observabilidad, SLI y justificación de SLO", h1),
    P(
        "<b>Logs, trazas y privacidad:</b> cada servicio emite JSON estructurado a <i>stdout</i> (pestaña <i>Logs</i> de Render) con <i>trace_id</i> y "
        "<i>span_id</i> propagados vía cabecera W3C <i>traceparent</i>. El parámetro <i>?lat=&amp;lng=</i> se redacta a <i>REDACTADO</i> en trazas, los teléfonos se "
        "enmascaran en logs y <i>uvicorn</i> corre con <i>--no-access-log</i>. Las métricas RED se exponen en <i>/metrics</i> con etiquetas de baja cardinalidad."
    ),
    tabla(sli_tbl, [3.2, 3.8, 3.2, 3.1, 4.3]),
    Spacer(1, 4),
    P("7.1 Justificación técnica, de dominio y política de Error Budget", h2),
    B("<b>Por qué ≥ 99,5 % en lecturas (y no 99,99 %):</b> PetCare Connect es un directorio geoespacial y canal de contacto (no un sistema clínico vital ni de pagos en tiempo real). Exigir 99,99 % (4,3 min/mes) obligaría a despliegue multirregión activo-activo y réplicas de pago con un costo injustificado. Con 99,5 % se dispone de <b>216 min/mes</b> de presupuesto de error para absorber despliegues, reinicios y fallos transitorios."),
    B("<b>Composición de disponibilidad en el BFF:</b> al degradar <i>pc-solicitudes</i> con fallback honesto (<i>X-Degradado: solicitudes</i>), la disponibilidad de <i>/v1/inicio</i> depende en serie solo de <i>pc-bff × pc-negocios × Neon(negocios)</i>. Esto se comprobó empíricamente en caos #1 (400/400 en HTTP 200 con <i>solicitudes</i> detenido) y caos #3 (99,67 % &gt; 99,5 % al perder una réplica de <i>negocios</i>)."),
    B("<b>Por qué p95 &lt; 500 ms en lecturas (caliente):</b> responde a un umbral de UX interactiva para refrescar el mapa Leaflet y filtros sin sensación de bloqueo. La base medida es <i>p95 = 88 ms</i> a 10 req/s, lo que deja ~412 ms de margen para latencia WAN en Virginia y búsquedas Haversine + <i>tsvector</i>. Además, 500 ms coincide exactamente con el cubo <i>le=\"0.5\"</i> de <i>pc_duracion_segundos</i> (medición directa sin interpolación) y queda debajo del techo de presupuesto con reintento (1.400 ms local). <i>Acotación plan gratuito:</i> el primer arranque en frío de Render Free (~45–60 s tras 15 min inactivo) se excluye del SLI en caliente y se elimina al migrar a Render Starter (Sección 9)."),
    B("<b>Por qué un SLO diferenciado en escrituras (≥ 99,0 %, p95 &lt; 800 ms):</b> <i>POST /v1/solicitudes</i> encadena 3 servicios en serie (<i>BFF → solicitudes → negocios</i>) más escritura transaccional en Neon y <b>no admite reintentos</b> automáticos (evita duplicados). Por ello su presupuesto de error (432 min/mes) y latencia objetivo son más holgados y coherentes con el timeout de escritura (900 ms local)."),
    B("<b>Política operativa del Error Budget:</b> consumo &lt; 50 % → ritmo normal de despliegues; consumo 50 %–100 % o <i>pc_breaker_estado = 1</i> sostenido (&gt; 1 min) → alerta y diagnóstico correlacionado por <i>trace_id</i>; consumo 100 % (&gt; 216 min/mes en lecturas) → congelamiento de cambios funcionales hasta resolver causa raíz o escalar a plan sin reposo."),
]

# ============================== 8. Runbook
E += [
    P("8. Runbook operativo", h1),
    B("<b>Despliegue inicial:</b> 1) Crear 2 proyectos en Neon; 2) Ejecutar <i>python tools/emitir_token.py claves</i>; 3) Desplegar en Render vía <i>render.yaml</i> o manual en orden: <i>pc-negocios → pc-solicitudes → pc-bff</i> pegando las URL y secretos en <i>Environment</i>."),
    B("<b>Calentamiento previo a sustentación:</b> ejecutar una sola vez <i>python tools/calentar.py &lt;URL_NEGOCIOS&gt; &lt;URL_SOLICITUDES&gt; &lt;URL_BFF&gt;</i> 5–10 minutos antes (verifica <i>/health/ready</i> = 200 sin agotar la cuota)."),
    B("<b>Reinicio:</b> desde el panel de Render → <i>Manual Deploy → Restart service</i>. Los datos permanecen intactos en Neon."),
    B("<b>Reversión (rollback):</b> en Render → pestaña <i>Deploys</i> → seleccionar el despliegue estable anterior → <i>Rollback to this deploy</i> (o revertir el commit en GitHub <i>main</i>)."),
    B("<b>Respaldo local (Anexo D):</b> <i>cp .env.example .env &amp;&amp; docker compose up -d --build</i>."),
]

# ============================== 9. Limites y costos
cost_tbl = [
    ["Recurso", "Límite plan gratuito", "Riesgo operativo", "Plan de migración a pago (aprox. USD/mes)"],
    ["Render Web (×3)", "Reposo a 15 min (~60 s arranque); 750 h/mes compartidas; disco efímero", "Primer request lento; si se hace polling continuo se agotan horas", "Starter ($7 × 3 = $21/mes): sin reposo ni límite de horas"],
    ["Neon PostgreSQL (×2)", "1 GB/proyecto, 100 h cómputo/mes, reposo a los 5 min", "Primera consulta tras reposo tarda 1–3 s (mitigado con timeout 30 s)", "Neon Launch ($19/mes por proyecto o compartido con esquemas separados): sin suspensión"],
    ["Geocodificador (OSM/HERE)", "Nominatim 1 req/s; HERE 250k req/mes gratis", "Límite de ráfaga o caída del proveedor externo", "Caché de zonas frecuentes en Redis y fallback local activo"],
]
E += [
    PageBreak(),
    P("9. Límites, costos y plan de migración", h1),
    tabla(cost_tbl, [3.0, 4.6, 4.6, 5.4]),
    Spacer(1, 5),
    P("10. Declaración de uso de herramientas", h1),
    P(
        "<b>Herramientas de IA utilizadas:</b> Claude (Anthropic) y Antigravity (Google DeepMind) en modo agente se utilizaron como apoyo para "
        "evolucionar la arquitectura del Parcial 2 hacia producción (tolerancia a Neon en <i>nucleo/datos.py</i>, validación PEM en <i>nucleo/seguridad.py</i>, "
        "interfaz web con geolocalización GPS + Leaflet + geocodificación en <i>bff_usuario</i>, flujo CI de GitHub Actions, pruebas y actualización del documento técnico)."
    ),
    P(
        "<b>Autoría y verificación:</b> el estudiante definió el dominio, los requisitos, el alcance y las decisiones de arquitectura, revisó y ejecutó "
        "la suite completa de pruebas automatizadas (<i>141 passed, 4 skipped</i> localmente sin PostgreSQL; integración real ejecutada en CI), validó los diagramas "
        "y se compromete a explicar y modificar cualquier componente durante la sustentación en vivo."
    ),
    Spacer(1, 20),
    P("Firma: <u>Darien Garcia Morales</u> &nbsp;&nbsp; Nombre: Darien Garcia Morales &nbsp;&nbsp; C.C.: 1044629517 &nbsp;&nbsp; Fecha: 01/12/2026", body),
]

salida = os.path.join(AQUI, "..", "PetCare_Connect_Documento_Tecnico.pdf")
doc = BaseDocTemplate(
    salida,
    pagesize=A4,
    leftMargin=1.6 * cm,
    rightMargin=1.6 * cm,
    topMargin=1.4 * cm,
    bottomMargin=1.6 * cm,
    title="PetCare Connect — Documento Técnico (Parcial Final)",
    author="Darien Garcia Morales",
)
LA = landscape(A4)
doc.addPageTemplates([
    PageTemplate(id="p", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")], onPage=pie),
    PageTemplate(id="ap", pagesize=LA, frames=[Frame(1.6 * cm, 1.6 * cm, LA[0] - 3.2 * cm, LA[1] - 3.0 * cm, id="g")], onPage=pie),
])
doc.build(E)
print("PDF generado:", salida)
