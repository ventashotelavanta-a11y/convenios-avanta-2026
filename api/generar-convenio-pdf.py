# api/generar-convenio-pdf.py
"""
API Serverless para generar PDFs de convenios - CON TARIFAS DINÁMICAS
Plantilla 2026 - VERSIÓN DEFINITIVA FINAL
Diseñada para Vercel
"""

from http.server import BaseHTTPRequestHandler
import json
import base64
import os
from datetime import datetime, timedelta, timezone
from reportlab.lib.pagesizes import letter
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader
from io import BytesIO
from xml.sax.saxutils import escape as esc
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.platypus import (BaseDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                Frame, PageTemplate, Flowable, KeepTogether)


# ─────────────────────────────────────────────────────────────────
#  CONSTANTES DE LAYOUT
#  Medidas calculadas con pdfmetrics para fuente Kodchasan 12pt:
#    "Habitación Sencilla King:" → 146.8 pts desde INDENT
#    "Habitación Doble Queen:"   → 148.6 pts desde INDENT
#  PRICE_COL = INDENT + 148.6 + 12 (gap) = 240  (columna fija)
#  POR_NOCHE_X = PRICE_COL + ancho aprox "$1.480,00" + gap
# ─────────────────────────────────────────────────────────────────
LEFT         = 60    # margen izquierdo del cuerpo
INDENT       = 80    # sangría habitaciones / bullets
SUB_INDENT   = 94    # sangría para "Para X personas"
PRICE_COL    = 240   # columna X FIJA para valores de precio
POR_NOCHE_X  = 340   # columna X FIJA para "  por noche"
SIGN_LEFT    = 80    # firma izquierda (Ricardo Peña)
SIGN_RIGHT   = 310   # firma derecha   (cliente)


def registrar_fuente(dir_api):
    """Registra Kodchasan desde el directorio de la API; fallback a Helvetica."""
    try:
        font_path = os.path.join(dir_api, 'Kodchasan-Medium.ttf')
        pdfmetrics.registerFont(TTFont('Kodchasan', font_path))
        print("Fuente Kodchasan registrada")
        return 'Kodchasan'
    except Exception as e:
        print(f"Kodchasan no disponible ({e}); usando Helvetica")
        return 'Helvetica'


def fmt_tarifa(val):
    """Formato moneda estilo MX: $1.000,00"""
    s = f"${val:,.2f}"
    return s.replace(',', '_').replace('.', ',').replace('_', '.')


# Calendario 2027: desde INICIO_ANIO_2027 los documentos se llaman "2027" (enero 2027 conserva las tarifas 2026);
# desde INICIO_PLANTILLA_2027 aplican las tarifas nuevas (tarifas-2027.json).
INICIO_ANIO_2027 = '2027-01-01'
INICIO_PLANTILLA_2027 = '2027-02-01'


def anio_plantilla(fecha):
    # ponytail: año de la plantilla según la fecha del convenio (2027 desde INICIO_PLANTILLA_2027)
    return '2027' if fecha >= INICIO_ANIO_2027 else '2026'


def tarifas_para(fecha, tipo='hotel'):
    # Tarifas que se aplican a un convenio con esa fecha (para registrarlas en las hojas de n8n)
    dir_api = os.path.dirname(os.path.abspath(__file__))
    archivo = 'tarifas-2027.json' if fecha >= INICIO_PLANTILLA_2027 else 'tarifas.json'
    with open(os.path.join(dir_api, archivo), 'r', encoding='utf-8') as f:
        td = json.load(f)
    b = td['tarifasVillas'] if tipo == 'villas' else td['tarifas']
    return {
        'kingSin': b['habitacionKingSinDesayuno'], 'queenSin': b['habitacionQueenSinDesayuno'],
        'kingAmericano': b['habitacionKingDesayunoAmericano'], 'queenAmericano': b['habitacionQueenDesayunoAmericano'],
        'kingBuffet': b['habitacionKingDesayunoBuffet'], 'queenBuffet': b['habitacionQueenDesayunoBuffet'],
    }


# ─────────────────────────────────────────────────────────────────
#  DISEÑO 2027 — mismo lenguaje visual que la cotización de Avanta
#  (verde/blanco, secciones numeradas, tablas). Se usa para convenios
#  con fecha desde INICIO_ANIO_2027; el diseño anterior queda para 2026.
# ─────────────────────────────────────────────────────────────────
V_VERDE, V_VERDE_OSC, V_VERDE_CLARO = HexColor('#7FA44A'), HexColor('#5F7F34'), HexColor('#E8F0DC')
V_TEXTO, V_GRIS, V_BORDE = HexColor('#1F2933'), HexColor('#6B7280'), HexColor('#D1D5DB')
V_BLANCO, V_FONDO = HexColor('#FFFFFF'), HexColor('#F9FAFB')
V_MLR, V_MTOP, V_MBOT = 42, 100, 55
V_CW = letter[0] - 2 * V_MLR
MESES_ES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
            'septiembre', 'octubre', 'noviembre', 'diciembre']


class TxtNegrita(Flowable):
    """Texto en negrita simulada (Kodchasan solo trae peso Medium): relleno + trazo fino."""
    def __init__(self, text, fuente, size=11, color=V_TEXTO, align='left'):
        super().__init__()
        self.text, self.fuente, self.size, self.color, self.align = text, fuente, size, color, align

    def wrap(self, aw, ah):
        self.width, self.height = aw, self.size * 1.35
        return self.width, self.height

    def draw(self):
        c = self.canv
        tw = pdfmetrics.stringWidth(self.text, self.fuente, self.size)
        x = {'left': 0, 'center': (self.width - tw) / 2, 'right': self.width - tw}[self.align]
        t = c.beginText(x, self.size * 0.32)
        t.setFont(self.fuente, self.size)
        t.setFillColor(self.color)
        c.setStrokeColor(self.color)
        c.setLineWidth(self.size * 0.035)
        t.setTextRenderMode(2)
        t.textOut(self.text)
        t.setTextRenderMode(0)
        c.drawText(t)


def crear_convenio_pdf_2027(numero_convenio, cliente, fecha, tarifas, año_vigencia, tipo, dir_api, fuente):
    villas = (tipo == 'villas')
    etq = 'Villa' if villas else 'Habitación'
    anio = anio_plantilla(fecha)
    desde_txt = None
    if fecha >= INICIO_PLANTILLA_2027:
        try:
            with open(os.path.join(dir_api, 'tarifas-2027.json'), 'r', encoding='utf-8') as f:
                td = json.load(f)
            desde_txt = td.get('vigenciaDesdeTexto')
            if año_vigencia is None:
                año_vigencia = td['version']
        except Exception as e:
            print(f"tarifas-2027.json no disponible ({e})")
    if año_vigencia is None:
        año_vigencia = anio
    if tarifas is None:
        tarifas = tarifas_para(fecha, tipo)

    P = lambda n, **k: ParagraphStyle(n, **{'fontName': fuente, 'textColor': V_TEXTO, **k})
    S = {
        'sub': P('sub', fontSize=10, textColor=V_GRIS, alignment=TA_CENTER, leading=13, spaceAfter=10),
        'lbl': P('lbl', fontSize=7.5, textColor=V_GRIS, leading=10),
        'val': P('val', fontSize=9.5, leading=13, spaceAfter=4),
        'nc': P('nc', fontSize=7.5, textColor=V_GRIS, alignment=TA_CENTER, leading=11),
        'ncb': P('ncb', fontSize=9, alignment=TA_CENTER, leading=12),
        'th': P('th', fontSize=8, textColor=V_BLANCO, alignment=TA_CENTER, leading=10),
        'room': P('room', fontSize=10, leading=13),
        'roomsub': P('roomsub', fontSize=7.5, textColor=V_GRIS, leading=10),
        'pn': P('pn', fontSize=7.5, textColor=V_GRIS, alignment=TA_CENTER, leading=10),
        'svc': P('svc', fontSize=9, alignment=TA_CENTER, leading=12),
        'just': P('just', fontSize=9, leading=14, alignment=TA_JUSTIFY, spaceAfter=5),
        'note': P('note', fontSize=9, leading=13, alignment=TA_JUSTIFY),
        'mut': P('mut', fontSize=8, textColor=V_GRIS, leading=11, alignment=TA_CENTER),
        'mutl': P('mutl', fontSize=7.5, textColor=V_GRIS, leading=10),
        'ctr': P('ctr', fontSize=9.5, alignment=TA_CENTER, leading=13),
        'sig': P('sig', fontSize=9, alignment=TA_CENTER, leading=12),
    }

    def linea():
        t = Table([['']], colWidths=[V_CW], rowHeights=[1])
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), V_BORDE),
                               ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0)]))
        return t

    def seccion(num, titulo):
        return [Spacer(1, 6), TxtNegrita(f"{num}   {titulo}", fuente, 11, V_VERDE), Spacer(1, 4)]

    def encabezado_pie(canvas, doc):
        canvas.saveState()
        try:
            logo = os.path.join(dir_api, 'logo_avanta_principal.jpg')
            if not os.path.exists(logo):
                logo = os.path.join(dir_api, 'logo_avanta_principal.png')
            canvas.drawImage(logo, (letter[0] - 72) / 2, letter[1] - 18 - 58, 72, 58,
                             preserveAspectRatio=True, mask='auto')
        except Exception as e:
            print(f"Logo no cargado: {e}")
        canvas.setStrokeColor(V_VERDE)
        canvas.setLineWidth(2)
        canvas.line(V_MLR, letter[1] - V_MTOP + 8, letter[0] - V_MLR, letter[1] - V_MTOP + 8)
        canvas.setStrokeColor(V_BORDE)
        canvas.setLineWidth(1)
        canvas.line(V_MLR, V_MBOT - 6, letter[0] - V_MLR, V_MBOT - 6)
        try:
            pie = os.path.join(dir_api, 'pie_de_pagina.jpg')
            if not os.path.exists(pie):
                pie = os.path.join(dir_api, 'pie_de_pagina.png')
            canvas.drawImage(pie, 0, 2, letter[0], letter[0] / 9.74, preserveAspectRatio=False, mask='auto')
        except Exception as e:
            print(f"Pie de pagina no cargado: {e}")
        canvas.restoreState()

    nombre = esc(f"{cliente.get('nombre', '')} {cliente.get('apellidos', '')}".strip())
    empresa = esc(cliente.get('empresa', 'Empresa'))
    correo = esc(cliente.get('email', '') or '')
    d = datetime.strptime(fecha, '%Y-%m-%d')
    # Fecha del documento = día del envío (hora de México, UTC-6 sin horario de verano); `fecha` solo elige plantilla/tarifas
    hoy = datetime.now(timezone(timedelta(hours=-6)))
    fecha_txt = f"{hoy.day:02d} de {MESES_ES[hoy.month - 1]} de {hoy.year}"
    if desde_txt:
        vig_label, vigencia_txt = 'Vigencia de tarifas a partir de:', desde_txt
    else:  # enero 2027: documento 2027 con tarifas 2026
        vig_label, vigencia_txt = 'Vigencia de tarifas', f"Hasta el 31 ene {d.year}"

    buf = BytesIO()
    doc = BaseDocTemplate(buf, pagesize=letter, leftMargin=V_MLR, rightMargin=V_MLR,
                          topMargin=V_MTOP, bottomMargin=V_MBOT)
    doc.addPageTemplates([PageTemplate(id='p', onPage=encabezado_pie, frames=[
        Frame(V_MLR, V_MBOT, V_CW, letter[1] - V_MTOP - V_MBOT,
              topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)])])
    st = []

    # Título + banda de datos del documento
    st += [TxtNegrita(f"CONVENIO {'VILLAS' if villas else 'HOTEL'} {anio}", fuente, 18, V_TEXTO, 'center'),
           Paragraph('Avanta Hotel &amp; Villas', S['sub'])]
    info = Table([[Paragraph('No. Convenio', S['nc']), Paragraph('Fecha del documento', S['nc']),
                   Paragraph(vig_label, S['nc'])],
                  [Paragraph(esc(str(numero_convenio)), S['ncb']), Paragraph(fecha_txt, S['ncb']),
                   Paragraph(vigencia_txt, S['ncb'])]], colWidths=[V_CW / 3] * 3)
    info.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), V_VERDE_CLARO), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                              ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                              ('LINEAFTER', (0, 0), (1, -1), 0.5, V_BORDE)]))
    st += [info, Spacer(1, 4), linea()]

    # 01 Datos del cliente
    st += seccion('01', 'DATOS DEL CLIENTE')
    cd = Table([[Paragraph('NOMBRE', S['lbl']), Paragraph('EMPRESA', S['lbl'])],
                [Paragraph(nombre, S['val']), Paragraph(empresa, S['val'])],
                [Paragraph('CORREO ELECTRÓNICO', S['lbl']), Paragraph('TIPO DE CONVENIO', S['lbl'])],
                [Paragraph(correo, S['val']), Paragraph('Villas' if villas else 'Hotel', S['val'])]],
               colWidths=[V_CW / 2] * 2)
    cd.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 3),
                            ('BOTTOMPADDING', (0, 0), (-1, -1), 3), ('LEFTPADDING', (0, 0), (-1, -1), 8),
                            ('BACKGROUND', (0, 0), (-1, -1), V_FONDO)]))
    st += [cd, Spacer(1, 4), linea()]

    # 02 Tarifas (nota de inicio de precios destacada)
    st += seccion('02', 'TARIFAS CONVENIO')
    if desde_txt:
        nota = Table([[TxtNegrita('NOTA', fuente, 9, V_VERDE_OSC),
                       Paragraph(f"Los precios aplican a partir del {desde_txt}.", S['note'])]],
                     colWidths=[48, V_CW - 48])
        nota.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), V_VERDE_CLARO), ('LINEBEFORE', (0, 0), (0, -1), 3, V_VERDE),
                                  ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 10),
                                  ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
        st += [nota, Spacer(1, 8)]

    def celda(v):
        return [TxtNegrita(f"${v:,.2f}", fuente, 11, V_TEXTO, 'center'), Paragraph('por noche', S['pn'])]  # mismo formato que la cotización

    def hab(nombre_hab, ocup):
        return [Paragraph(nombre_hab, S['room']), Paragraph(ocup, S['roomsub'])]

    rows = [[Paragraph(h, S['th']) for h in (f"TIPO DE {etq.upper()}", 'SIN DESAYUNO', 'DESAYUNO AMERICANO', 'DESAYUNO BUFFET')],
            [hab(f'{etq} Sencilla King', 'Sin desayuno: 1 o 2 personas<br/>Con desayuno: 1 persona'),
             celda(tarifas['kingSin']), celda(tarifas['kingAmericano']), celda(tarifas['kingBuffet'])],
            [hab(f'{etq} Doble Queen', '2 personas'),
             celda(tarifas['queenSin']), celda(tarifas['queenAmericano']), celda(tarifas['queenBuffet'])]]
    tt = Table(rows, colWidths=[V_CW * 0.34, V_CW * 0.22, V_CW * 0.22, V_CW * 0.22])
    tt.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), V_VERDE), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                            ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                            ('LEFTPADDING', (0, 0), (-1, -1), 6), ('GRID', (0, 0), (-1, -1), 0.5, V_BORDE),
                            ('BACKGROUND', (0, 2), (-1, 2), V_FONDO)]))
    st += [tt, Spacer(1, 3), Paragraph('Importes en pesos mexicanos (MXN).', S['mutl']), Spacer(1, 4), linea()]

    # 03 Servicios
    st += seccion('03', 'SERVICIOS INCLUIDOS')
    sv = Table([[Paragraph(t, S['svc']) for t in ('Wi-Fi de alta velocidad gratuito',
                                                  'Sala de reuniones y espacio de trabajo para hasta 12 personas',
                                                  'Estacionamiento gratuito')]], colWidths=[V_CW / 3] * 3)
    sv.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), V_FONDO), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                            ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                            ('LINEAFTER', (0, 0), (1, -1), 0.5, V_BORDE), ('LINEABOVE', (0, 0), (-1, 0), 2, V_VERDE)]))
    st += [sv, Spacer(1, 4), linea()]

    # 04 Especificaciones
    st += seccion('04', 'ESPECIFICACIONES DE TARIFAS CONVENIO')
    if desde_txt:
        vig = f"Tarifa vigente del {desde_txt} al 31 de diciembre de {año_vigencia}."
    else:  # enero 2027: documento 2027 con tarifas 2026
        vig = "Tarifa vigente hasta el 31 de enero de 2027."
    n = lambda i: f'<font color="#5F7F34">{i}.</font>&nbsp;&nbsp;'
    st += [Paragraph(n(1) + 'La tarifa convenio está disponible únicamente para reservaciones realizadas directamente '
                     'con el hotel, a través de nuestro motor de reservaciones con el código promocional: AVANTA.', S['just']),
           Paragraph(n(2) + vig + ' A partir de esa fecha el presente convenio continuará (no tiene vencimiento) '
                     'con las respectivas actualizaciones de tarifa y documento.', S['just']),
           Paragraph(n(3) + 'Todas las reservaciones están sujetas a disponibilidad.', S['just'])]

    # Cierre y firmas (juntos, para que no se separen entre páginas)
    firmas = Table([['', '', ''], [Paragraph('Ricardo Peña Covarrubias', S['sig']), '', Paragraph(nombre, S['sig'])],
                    [Paragraph('Avanta Hotel &amp; Villas', S['mut']), '', Paragraph(empresa, S['mut'])]],
                   colWidths=[V_CW / 2 - 30, 60, V_CW / 2 - 30], rowHeights=[8, None, None])
    firmas.setStyle(TableStyle([('TOPPADDING', (0, 1), (-1, 1), 4)]))  # sin línea de firma: se considera firmado
    st.append(KeepTogether([Spacer(1, 4), Paragraph('Agradecemos su confianza.', S['ctr']), Spacer(1, 6), firmas]))

    doc.build(st)
    return buf.getvalue()


def crear_convenio_pdf(numero_convenio, cliente, fecha, tarifas=None, año_vigencia=None, tipo='hotel'):
    """
    Genera el PDF del convenio Avanta 2026.
    - Tipografia Kodchasan
    - Logo y pie de pagina desde imagen
    - 3 bloques de tarifas: Sin desayuno / Americano / Buffet
    - Precios alineados en columna FIJA (PRICE_COL)
    - Subtextos con sangria propia (SUB_INDENT)
    - Firmas en dos columnas (SIGN_LEFT / SIGN_RIGHT)
    - Nombre de archivo: Convenio_(Empresa).pdf
    """

    dir_api = os.path.dirname(os.path.abspath(__file__))
    fuente  = registrar_fuente(dir_api)

    if anio_plantilla(fecha) == '2027':  # plantilla 2027: diseño estilo cotización
        return crear_convenio_pdf_2027(numero_convenio, cliente, fecha, tarifas, año_vigencia, tipo, dir_api, fuente)

    desde_txt = None  # texto de inicio de vigencia (solo plantilla 2027)
    villas = (tipo == 'villas')  # versión Villas: usa tarifasVillas y etiqueta 'Villa'
    etq = 'Villa' if villas else 'Habitación'
    # ── TARIFAS ──────────────────────────────────────────────────
    if tarifas is None:
        try:
            archivo = 'tarifas-2027.json' if fecha >= INICIO_PLANTILLA_2027 else 'tarifas.json'
            with open(os.path.join(dir_api, archivo), 'r', encoding='utf-8') as f:
                td = json.load(f)
            desde_txt = td.get('vigenciaDesdeTexto')
            base = td['tarifasVillas'] if villas else td['tarifas']
            tarifas = {
                'kingSin':        base['habitacionKingSinDesayuno'],
                'queenSin':       base['habitacionQueenSinDesayuno'],
                'kingAmericano':  base['habitacionKingDesayunoAmericano'],
                'queenAmericano': base['habitacionQueenDesayunoAmericano'],
                'kingBuffet':     base['habitacionKingDesayunoBuffet'],
                'queenBuffet':    base['habitacionQueenDesayunoBuffet'],
            }
            if año_vigencia is None:
                año_vigencia = td['version']
            print(f"Tarifas cargadas: {tarifas}")
        except Exception as e:
            print(f"tarifas.json no disponible ({e}); usando defaults")
            tarifas = {
                'kingSin': 800,       'queenSin': 1000,
                'kingAmericano': 965, 'queenAmericano': 1330,
                'kingBuffet': 1040,   'queenBuffet': 1480,
            }

    if año_vigencia is None:
        año_vigencia = str(datetime.now().year)

    # ── CANVAS ───────────────────────────────────────────────────
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter            # 612 x 792 pts
    RIGHT = width - 60                # 552

    negro = HexColor('#333333')
    gris  = HexColor('#888888')

    c.setFillColor(negro)
    y = height - 55                   # posicion Y inicial

    # ════════════════════════════════════════════════════════════
    #  LOGO
    # ════════════════════════════════════════════════════════════
    try:
        logo_path = os.path.join(dir_api, 'logo_avanta_principal.jpg')
        if not os.path.exists(logo_path):
            logo_path = os.path.join(dir_api, 'logo_avanta_principal.png')
        c.drawImage(ImageReader(logo_path), LEFT, y - 20,
                    width=150, height=60, preserveAspectRatio=True, mask='auto')
    except Exception as e:
        print(f"Logo no cargado: {e}")
        c.setFont(fuente, 18)
        c.drawString(LEFT, y, 'AVANTA Hotel & Villas')

    # ════════════════════════════════════════════════════════════
    #  FECHA (alineada a la derecha)
    # ════════════════════════════════════════════════════════════
    meses = {
        'January':'enero',   'February':'febrero', 'March':'marzo',
        'April':'abril',     'May':'mayo',          'June':'junio',
        'July':'julio',      'August':'agosto',     'September':'septiembre',
        'October':'octubre', 'November':'noviembre','December':'diciembre',
    }
    fecha_str = datetime.strptime(fecha, '%Y-%m-%d').strftime('%d de %B de %Y')
    for en, es in meses.items():
        fecha_str = fecha_str.replace(en, es)

    c.setFont(fuente, 12)
    c.drawString(RIGHT - c.stringWidth(fecha_str, fuente, 12), y, fecha_str)

    y -= 75

    # ════════════════════════════════════════════════════════════
    #  DATOS DEL CLIENTE
    # ════════════════════════════════════════════════════════════
    nombre_completo = f"{cliente.get('nombre','')} {cliente.get('apellidos','')}".strip()
    empresa         = cliente.get('empresa', 'Empresa')

    # Helper: dibuja una línea; negrita simulada (Kodchasan solo trae peso Medium) con trazo fino
    def texto(x, yy, s, size=12, negrita=False, ws=0):
        t = c.beginText(x, yy)
        t.setFont(fuente, size)
        if negrita:
            c.setStrokeColor(negro)
            c.setLineWidth(0.45)
            t.setTextRenderMode(2)
        if ws:
            t.setWordSpace(ws)
        t.textOut(s)
        t.setTextRenderMode(0)   # el estado gráfico persiste: se restablece
        t.setWordSpace(0)
        c.drawText(t)

    # Helper: párrafo justificado (la última línea queda a la izquierda)
    def draw_wrapped(text, x, size=12, line_h=15):
        nonlocal y
        max_w = RIGHT - x
        lineas = []
        actual = []
        for word in text.split():
            if pdfmetrics.stringWidth(' '.join(actual + [word]), fuente, size) <= max_w:
                actual.append(word)
            else:
                lineas.append(actual)
                actual = [word]
        if actual:
            lineas.append(actual)
        for i, palabras in enumerate(lineas):
            ln = ' '.join(palabras)
            extra = 0
            if i < len(lineas) - 1 and len(palabras) > 1:
                extra = (max_w - pdfmetrics.stringWidth(ln, fuente, size)) / (len(palabras) - 1)
            texto(x, y, ln, size, ws=extra)
            y -= line_h

    c.setFont(fuente, 12)
    c.setFillColor(negro)
    c.drawString(LEFT, y, nombre_completo)
    y -= 18
    if villas:
        titulo = f"Convenio Villas {anio_plantilla(fecha)} con {empresa}"
    elif anio_plantilla(fecha) == '2027':  # plantilla 2027: los dos convenios se nombran Hotel / Villas
        titulo = f"Convenio Hotel 2027 con {empresa}"
    else:
        titulo = f"Convenio Avanta con {empresa}"
    texto(LEFT, y, titulo, negrita=True)
    y -= 22
    c.drawString(LEFT, y, 'Por parte de Avanta Hotel & Villas.')
    y -= 15
    # Wrap dinámico: evita desbordamiento con nombres de empresa largos
    draw_wrapped(
        (f"Encontrará nuestros planes de hospedaje en Villas, flexibles y especiales para {empresa}" if villas
         else f"Encontrará nuestros planes de hospedaje flexibles especiales para {empresa}"),
        LEFT, size=12, line_h=15
    )
    y -= 13

    if desde_txt:  # plantilla 2027: aviso visible de inicio de precios
        c.setFont(fuente, 12)
        c.drawString(LEFT, y, f"Nota: los precios aplican a partir del {desde_txt}.")
        y -= 20

    # ════════════════════════════════════════════════════════════
    #  HELPER: bloque de tarifas con columna de precios alineada
    # ════════════════════════════════════════════════════════════
    def bloque_tarifas(titulo, king_val, queen_val, king_pers, queen_pers):
        nonlocal y

        # Título del bloque
        c.setFont(fuente, 12)
        c.setFillColor(negro)
        texto(LEFT, y, titulo, negrita=True)
        y -= 18

        def fila(label, valor):
            nonlocal y
            c.setFont(fuente, 12)
            c.setFillColor(negro)
            # Etiqueta (izquierda fija)
            c.drawString(INDENT, y, label)
            # Precio (columna fija — independiente del largo de la etiqueta)
            texto(PRICE_COL, y, fmt_tarifa(valor), negrita=True)
            # "  por noche" (columna fija a continuacion del precio)
            c.drawString(POR_NOCHE_X, y, '  por noche')

        def sub(texto):
            nonlocal y
            y -= 13
            c.setFillColor(gris)
            c.setFont(fuente, 10)
            c.drawString(SUB_INDENT, y, texto)
            y -= 14
            c.setFillColor(negro)

        fila(f'{etq} Sencilla King:', king_val)
        sub(king_pers)
        fila(f'{etq} Doble Queen:', queen_val)
        sub(queen_pers)
        y -= 6

    # ── Bloque 1: Sin desayuno ───────────────────────────────────
    bloque_tarifas('Tarifas sin desayuno',
                   tarifas['kingSin'],       tarifas['queenSin'],
                   'Para 1 o 2 personas',    'Para 2 personas')

    # ── Bloque 2: Desayuno Americano ─────────────────────────────
    bloque_tarifas('Tarifas con desayuno Americano',
                   tarifas['kingAmericano'], tarifas['queenAmericano'],
                   'Para 1 persona',         'Para 2 personas')

    # ── Bloque 3: Desayuno Buffet ────────────────────────────────
    bloque_tarifas('Tarifas con desayuno Buffet',
                   tarifas['kingBuffet'],    tarifas['queenBuffet'],
                   'Para 1 persona',         'Para 2 personas')

    # ════════════════════════════════════════════════════════════
    #  SERVICIOS
    # ════════════════════════════════════════════════════════════
    c.setFont(fuente, 12)
    c.setFillColor(negro)
    texto(LEFT, y, 'Ofrecemos servicios de:', negrita=True)
    y -= 18

    for srv in [
        'Wi-Fi de alta velocidad gratuito',
        'Sala de reuniones y espacio de trabajo para hasta 12 personas',
        'Estacionamiento gratuito',
    ]:
        c.drawString(INDENT, y, f"• {srv}")
        y -= 15
    y -= 10

    # ════════════════════════════════════════════════════════════
    #  ESPECIFICACIONES
    # ════════════════════════════════════════════════════════════
    texto(LEFT, y, 'Especificaciones de tarifas convenio:', negrita=True)
    y -= 18

    if desde_txt:  # plantilla 2027: vigencia con fecha de inicio
        lineas_vigencia = [
            f"Tarifa vigente del {desde_txt} al 31 de diciembre de {año_vigencia}.",
            "A partir de esa fecha el presente convenio continuará (no tiene vencimiento)",
            "con las respectivas actualizaciones de tarifa y documento",
        ]
    elif anio_plantilla(fecha) == '2027':  # enero 2027: documento 2027 con tarifas 2026
        lineas_vigencia = [
            "Tarifa vigente hasta el 31 de enero de 2027. A partir de esa fecha el presente",
            "convenio continuará (no tiene vencimiento) con las respectivas actualizaciones",
            "de tarifa y documento",
        ]
    else:
        lineas_vigencia = [
            f"Tarifa vigente hasta el 31 de diciembre de {año_vigencia}. A partir de esa fecha el presente",
            "convenio continuará (no tiene vencimiento) con las respectivas actualizaciones",
            "de tarifa y documento",
        ]

    for parrafo in [
        "La tarifa convenio está disponible únicamente para reservaciones realizadas directamente con el hotel, a través de nuestro motor de reservaciones con el código Promocional: AVANTA",
        " ".join(lineas_vigencia),
        "Todas las reservaciones están sujetas a disponibilidad.",
    ]:
        draw_wrapped(parrafo, LEFT)
    y -= 14

    # ════════════════════════════════════════════════════════════
    #  DESPEDIDA
    # ════════════════════════════════════════════════════════════
    c.drawString(LEFT, y, 'Agradecemos su confianza.')
    y -= 28 if desde_txt else 50  # 2027: la nota de vigencia ocupa espacio, se compacta hasta la firma

    # ════════════════════════════════════════════════════════════
    #  FIRMAS  (dos columnas alineadas)
    # ════════════════════════════════════════════════════════════
    c.setFont(fuente, 11)
    c.drawString(SIGN_LEFT,  y, 'Ricardo Peña Covarrubias')
    c.drawString(SIGN_RIGHT, y, nombre_completo)
    y -= 15
    c.drawString(SIGN_LEFT,  y, 'Avanta Hotel & Villas')
    c.drawString(SIGN_RIGHT, y, empresa)

    # ════════════════════════════════════════════════════════════
    #  PIE DE PÁGINA (imagen al fondo)
    # ════════════════════════════════════════════════════════════
    try:
        pie_path = os.path.join(dir_api, 'pie_de_pagina.jpg')
        if not os.path.exists(pie_path):
            pie_path = os.path.join(dir_api, 'pie_de_pagina.png')
        c.drawImage(ImageReader(pie_path), 0, 0,
                    width=width, height=32, preserveAspectRatio=False, mask='auto')
    except Exception as e:
        print(f"Pie de pagina no cargado: {e}")

    # ── GUARDAR ──────────────────────────────────────────────────
    c.save()
    data = buffer.getvalue()
    buffer.close()
    return data


# ═════════════════════════════════════════════════════════════════
#  HANDLER VERCEL
# ═════════════════════════════════════════════════════════════════
class handler(BaseHTTPRequestHandler):

    def set_cors_headers(self):
        self.send_header('Access-Control-Allow-Credentials', 'true')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET,OPTIONS,POST,PUT')
        self.send_header('Access-Control-Allow-Headers',
                         'X-CSRF-Token, X-Requested-With, Accept, Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self.set_cors_headers()
        self.end_headers()

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', 0))
            data   = json.loads(self.rfile.read(length).decode('utf-8'))

            numero_convenio = data.get('numeroConvenio')
            cliente         = data.get('cliente', {})
            fecha           = data.get('fecha')
            tarifas         = data.get('tarifas')
            año_vigencia    = data.get('añoVigencia')
            tipo            = data.get('tipoHabitacion', 'hotel')  # 'hotel' | 'villas'

            if not numero_convenio or not cliente or not fecha:
                raise ValueError("Faltan datos requeridos")

            pdf_bytes  = crear_convenio_pdf(numero_convenio, cliente, fecha,
                                            tarifas=tarifas, año_vigencia=año_vigencia, tipo=tipo)
            pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')

            empresa_nombre = cliente.get('empresa', 'empresa')
            if tipo == 'villas':
                file_name = f"Convenio Villas {anio_plantilla(fecha)} ({empresa_nombre}).pdf"
            elif anio_plantilla(fecha) == '2027':
                file_name = f"Convenio Hotel 2027 ({empresa_nombre}).pdf"
            else:
                file_name = f"Convenio_({empresa_nombre}).pdf"

            try:
                tarifas_aplicadas = tarifas_para(fecha, tipo)
            except Exception:
                tarifas_aplicadas = None
            resp = {
                'anioPlantilla':  anio_plantilla(fecha),
                'tipoConvenio':   tipo,
                'tarifasAplicadas': tarifas_aplicadas,
                'success':        True,
                'message':        'Convenio generado exitosamente - Plantilla 2026',
                'numeroConvenio': numero_convenio,
                'fileName':       file_name,
                'pdfBase64':      pdf_base64,
                'cliente': {
                    'nombre':  f"{cliente.get('nombre','')} {cliente.get('apellidos','')}".strip(),
                    'empresa': cliente.get('empresa'),
                    'email':   cliente.get('email'),
                },
                'tarifas':     tarifas,
                'añoVigencia': año_vigencia,
            }

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.set_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode('utf-8'))

        except Exception as e:
            err = {'success': False, 'error': str(e),
                   'message': f'Error al generar convenio: {str(e)}'}
            self.send_response(500)
            self.send_header('Content-Type', 'application/json')
            self.set_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(err).encode('utf-8'))

    def do_GET(self):
        resp = {
            'status':   'active',
            'version':  'Plantilla 2026 — Columnas alineadas + Kodchasan + Americano/Buffet',
            'endpoint': '/api/generar-convenio-pdf',
        }
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.set_cors_headers()
        self.end_headers()
        self.wfile.write(json.dumps(resp).encode('utf-8'))
