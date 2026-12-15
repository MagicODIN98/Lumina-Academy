"""Extracción de exámenes en dos pasadas.

Pasada 1 (texto): la IA extrae preguntas, opciones y respuestas como siempre, y por
    cada pregunta solo MARCA si lleva imagen (numero, pagina, tiene_imagen,
    ubicacion_imagen). No describe ni transcribe imágenes.
Pasada 2 (imágenes): solo para las páginas donde la pasada 1 marcó imágenes, la IA
    devuelve la caja de cada figura; aquí se recorta, se guarda en assets/ y se
    asocia a su pregunta. Al final se concilia lo esperado con lo encontrado y se
    devuelven avisos para que la persona los revise.

Este módulo no depende de Tkinter ni de ningún proveedor: la llamada al modelo de
visión se recibe como función `llamar_vision(imagenes_b64, prompt) -> str`.
"""
import base64
import hashlib
import io
import json
import math
import os
import re
import time
from collections import defaultdict

from esquema_dataset import ROLES
from llamadas_ia import es_fatal

ASSETS_DIR = "modeloIA/dataset/assets"
MARCADOR_PAGINA = "[[PÁGINA {}]]"
_RE_MARCADOR = re.compile(r"\[\[PÁGINA (\d+)\]\]")
EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")

LADO_MAX_ENVIO = 1600          # px del lado largo que se manda al modelo (las cajas son relativas)
MARGEN = 0.012                 # relleno alrededor de la caja, como fracción de la página
AREA_MIN, AREA_MAX = 0.004, 0.85   # una figura válida ocupa entre 0.4 % y 85 % de la página

# Segunda señal por si la IA olvida marcar `tiene_imagen`: palabras que casi siempre
# acompañan a una figura. Solo se usa para PREGUNTAR en la pasada 2, nunca para inventar.
_RE_SOSPECHA = re.compile(
    r"\b(figura|gr[aá]fica|gr[aá]fico|diagrama|mapa|esquema|ilustraci[oó]n|plano|"
    r"siguiente\s+(imagen|figura|gr[aá]fica|mapa|diagrama|esquema|ilustraci[oó]n))\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- lectura del PDF
MIN_CARACTERES_PAGINA = 80     # una página con menos texto que esto se trata como imagen
LECTURA_VERSION = 1            # súbela si cambia cómo se clasifican las páginas (invalida la lectura guardada)
RENDER_VERSION = 1             # súbela si cambia cómo se convierten las páginas a imagen


def leer_pdf_por_paginas(ruta, progreso=None, minimo=MIN_CARACTERES_PAGINA):
    """Decide página por página qué se lee como texto y qué como imagen.

    Devuelve (texto_con_marcadores, paginas_imagen, total_paginas). Un PDF mezclado (algunas
    páginas con texto y otras escaneadas) se procesa completo; las páginas totalmente vacías
    se omiten. Una página cuenta como texto si trae >= `minimo` caracteres (o >= 20 y ninguna imagen).
    """
    try:
        import pdfplumber
    except ImportError:
        raise Exception("Instala pdfplumber:\n  pip install pdfplumber")
    texto, paginas_imagen = "", []
    with pdfplumber.open(ruta) as pdf:
        total = len(pdf.pages)
        for i, pagina in enumerate(pdf.pages, 1):
            if progreso:
                progreso(f"Leyendo pagina {i}/{total}...")
            t = (pagina.extract_text() or "").strip()
            hay_imagen = bool(pagina.images)
            if len(t) >= minimo or (len(t) >= 20 and not hay_imagen):
                texto += con_marcador(i, t)
            elif t or hay_imagen or pagina.curves or pagina.rects or pagina.lines:
                paginas_imagen.append(i)           # escaneada, o con una figura y casi sin texto
    return texto, paginas_imagen, total


# ---------------------------------------------------------------- pasada 1
def con_marcador(num_pagina, texto):
    """Texto de una página con su marcador, para no perder el número de página."""
    return f"{MARCADOR_PAGINA.format(num_pagina)}\n{texto}\n"


def trocear_con_paginas(texto, tam):
    """Como cortar el texto cada `tam` caracteres, pero sin partir un marcador y
    dejando en cada trozo el número de la página en la que empieza."""
    marcadores = [(m.start(), m.end(), int(m.group(1))) for m in _RE_MARCADOR.finditer(texto)]
    chunks, i, n = [], 0, len(texto)
    while i < n:
        j = min(i + tam, n)
        for ini, fin, _ in marcadores:
            if ini < j < fin:                      # el corte caería dentro de un marcador
                j = ini if ini > i else fin
                break
        chunk = texto[i:j].strip()
        if chunk:
            if not chunk.startswith("[[PÁGINA"):
                previas = [num for ini, _, num in marcadores if ini < i]
                if previas:
                    chunk = f"{MARCADOR_PAGINA.format(previas[-1])} (continuación)\n{chunk}"
            chunks.append(chunk)
        i = j
    return chunks


def instrucciones_pasada1(modo):
    """Texto que se añade al prompt de extracción. modo: 'texto' o 'imagenes'."""
    if modo == "imagenes":
        pagina = ("el número de la imagen donde empieza la pregunta, contando desde 1 la primera "
                  "imagen que recibes (entero)")
    else:
        pagina = ("el número del marcador [[PÁGINA n]] más reciente que aparece antes de la pregunta "
                  "(entero, o null si no hay marcadores)")
    return f"""4. Para cada pregunta indica además:
   - "numero": el número de la pregunta tal como está impreso en el examen (entero, o null si no lo trae).
   - "pagina": {pagina}.
   - "tiene_imagen": true si la pregunta NECESITA una figura, gráfica, mapa, diagrama, esquema, plano o imagen
     para poder contestarse (en el enunciado o en las opciones); false si todo viene en texto.
     Una tabla escrita con texto NO cuenta como imagen.
   - "ubicacion_imagen": "enunciado" si la figura acompaña a la pregunta, "opciones" si las opciones A-D son
     imágenes, "compartida" si varias preguntas seguidas dependen de la misma figura; null si no hay imagen.
5. NO describas ni transcribas las imágenes: solo marca que existen. Si el texto dice que hay una figura
   y tú no la ves, igual pon "tiene_imagen": true."""


CAMPOS_JSON_PASADA1 = ('"numero": 14,\n        "pagina": 5,\n        "tiene_imagen": false,\n'
                       '        "ubicacion_imagen": null,')


def _entero(valor):
    m = re.search(r"\d+", str(valor)) if valor is not None else None
    return int(m.group()) if m else None


def _booleano(valor):
    if isinstance(valor, str):
        return valor.strip().lower() in ("true", "si", "sí", "1", "yes")
    return bool(valor)


def sospecha_imagen(texto):
    return bool(_RE_SOSPECHA.search(str(texto or "")))


def marcar_fuente(preguntas, archivo, offset_pagina=0, paginas=None):
    """Convierte los campos de la pasada 1 en `fuente` (se guarda) y `_imagen` (temporal).

    Para grupos de imágenes la IA cuenta desde 1 dentro del grupo; se convierte a página real:
    con `paginas` (lista de las páginas reales que recibió, en orden) o, si son contiguas, con
    `offset_pagina`. Con marcadores de texto no hace falta ninguno de los dos.
    """
    for p in preguntas:
        pagina = _entero(p.pop("pagina", None))
        if pagina is not None and paginas is not None:
            pagina = paginas[pagina - 1] if 1 <= pagina <= len(paginas) else None
        elif pagina is not None:
            pagina += offset_pagina
        numero = _entero(p.pop("numero", None))
        tiene = _booleano(p.pop("tiene_imagen", False))
        rol = str(p.pop("ubicacion_imagen", "") or "").strip().lower()
        if rol not in ROLES:
            rol = "enunciado" if tiene else None
        p["fuente"] = {"archivo": archivo, "pagina": pagina, "numero": numero}
        p["_imagen"] = {"esperada": tiene, "rol": rol,
                        "sospechosa": (not tiene) and sospecha_imagen(p.get("pregunta"))}
    return preguntas


# ---------------------------------------------------------------- pasada 2
def prompt_localizacion(esperadas):
    lista = json.dumps(esperadas, ensure_ascii=False, indent=1)
    return f"""Esta imagen es UNA página de un examen. Localiza las figuras (gráficas, mapas, diagramas, esquemas, imágenes) que necesitan estas preguntas:

{lista}

Para cada elemento devuelve la caja que encierra SU figura completa (con título, ejes, leyendas y pie de figura). NO incluyas el texto del enunciado ni las opciones; la única excepción es "rol": "opciones", donde debes encerrar las opciones que son imágenes.
- Coordenadas ENTERAS de 0 a 1000, relativas al ancho y al alto de la página. (0,0) es la esquina superior izquierda.
- Si "posible" es true y ninguna figura de la página corresponde a esa pregunta, pon "encontrada": false.
- Si varias preguntas comparten la misma figura, repite la misma caja en cada una.
- Si ves otra figura que no corresponde a ninguna pregunta de la lista, agrégala en "otras".

Devuelve ÚNICAMENTE este JSON:
{{"figuras": [{{"id": "p5-3", "encontrada": true, "bbox": {{"x_min": 100, "y_min": 250, "x_max": 900, "y_max": 560}}}}],
 "otras": [{{"bbox": {{"x_min": 0, "y_min": 0, "x_max": 10, "y_max": 10}}, "comentario": "qué es"}}]}}"""


def parsear_json(texto):
    texto = texto.strip()
    if texto.startswith("```"):
        partes = texto.split("```")
        texto = partes[1] if len(partes) > 1 else texto
        if texto.startswith("json"):
            texto = texto[4:]
    inicio, fin = texto.find("{"), texto.rfind("}") + 1
    if inicio != -1 and fin > inicio:
        texto = texto[inicio:fin]
    return json.loads(texto.strip())


def rescatar_objetos(texto):
    """Preguntas completas y válidas de una respuesta JSON dañada o cortada a la mitad."""
    pos = texto.find('"preguntas"')
    corchete = texto.find("[", pos) if pos != -1 else -1
    resto = texto[corchete + 1:] if corchete != -1 else texto
    objetos, profundidad, inicio, en_cadena, escape = [], 0, 0, False, False
    for i, ch in enumerate(resto):
        if en_cadena:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                en_cadena = False
        elif ch == '"':
            en_cadena = True
        elif ch == "{":
            if profundidad == 0:
                inicio = i
            profundidad += 1
        elif ch == "}" and profundidad:
            profundidad -= 1
            if profundidad == 0:
                try:
                    objetos.append(json.loads(resto[inicio:i + 1]))
                except ValueError:
                    pass
    return [o for o in objetos if isinstance(o, dict) and "pregunta" in o]


def normalizar_bbox(b):
    """(x0, y0, x1, y1) en fracciones 0-1, o None si la caja no es utilizable."""
    try:
        if "box_2d" in b:                                   # formato nativo de Gemini: y, x, y, x
            y0, x0, y1, x1 = b["box_2d"]
        else:
            x0, y0, x1, y1 = (b[k] for k in ("x_min", "y_min", "x_max", "y_max"))
        vals = [float(v) for v in (x0, y0, x1, y1)]
    except (KeyError, TypeError, ValueError):
        return None
    mayor = max(vals)
    if mayor <= 1.0 and any(0 < v < 1 for v in vals):
        escala = 1.0                                        # ya venían como fracciones
    elif mayor <= 1000:
        escala = 1000.0
    else:
        return None                                         # escala desconocida (¿píxeles?)
    x0, y0, x1, y1 = (v / escala for v in vals)
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    x0, y0, x1, y1 = max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1)
    if not AREA_MIN <= (x1 - x0) * (y1 - y0) <= AREA_MAX:
        return None
    return (x0, y0, x1, y1)


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def recortar(pagina_pil, bbox, margen=MARGEN):
    w, h = pagina_pil.size
    x0, y0, x1, y1 = bbox
    return pagina_pil.crop((int(max(0.0, x0 - margen) * w), int(max(0.0, y0 - margen) * h),
                            math.ceil(min(1.0, x1 + margen) * w), math.ceil(min(1.0, y1 + margen) * h)))


def _guardar_bytes(datos, extension, dir_assets):
    nombre = f"fig_{hashlib.sha1(datos).hexdigest()[:12]}{extension}"
    os.makedirs(dir_assets, exist_ok=True)
    destino = os.path.join(dir_assets, nombre)
    if not os.path.exists(destino):                  # mismo contenido = mismo archivo (sin duplicados)
        with open(destino, "wb") as f:
            f.write(datos)
    return destino.replace(os.sep, "/")


def guardar_recorte(imagen_pil, dir_assets=ASSETS_DIR):
    buf = io.BytesIO()
    imagen_pil.convert("RGB").save(buf, format="PNG", optimize=True)
    return _guardar_bytes(buf.getvalue(), ".png", dir_assets)


def importar_imagen(ruta_origen, dir_assets=ASSETS_DIR):
    """Copia una imagen elegida a mano a assets/ y devuelve su ruta relativa."""
    with open(ruta_origen, "rb") as f:
        datos = f.read()
    return _guardar_bytes(datos, os.path.splitext(ruta_origen)[1].lower() or ".png", dir_assets)


def contar_paginas(ruta):
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(ruta)
        try:
            return len(pdf)
        finally:
            pdf.close()
    return 1 if ext in EXT_IMAGEN else 0


def renderizar_paginas(ruta, paginas, escala=2.0):
    """{n_pagina: imagen PIL} solo de las páginas pedidas (1 = primera)."""
    ext = os.path.splitext(ruta)[1].lower()
    salida = {}
    if ext == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(ruta)
        try:
            for n in paginas:
                if 1 <= n <= len(pdf):
                    salida[n] = pdf[n - 1].render(scale=escala).to_pil().convert("RGB")
        finally:
            pdf.close()
    elif ext in EXT_IMAGEN and 1 in paginas:
        from PIL import Image
        salida[1] = Image.open(ruta).convert("RGB")
    return salida


class PaginasPDF:
    """Páginas escaneadas de un PDF que se convierten a imagen SOLO cuando hacen falta.

    Convertir una página tarda ~0.5 s; con 90 páginas son minutos. Así, las partes que ya están en
    el progreso guardado no se convierten otra vez: la huella de cada grupo se calcula sin renderizar.
    """

    def __init__(self, ruta, paginas, huella_doc="", escala=2.0):
        self.ruta = ruta
        self.paginas = list(paginas)          # números reales de página (1 = primera)
        self.huella_doc = huella_doc
        self.escala = escala

    def __len__(self):
        return len(self.paginas)

    def huella(self, a, b):
        """Identifica el grupo paginas[a:b] sin convertirlo (documento + páginas + parámetros)."""
        return (f"{self.huella_doc}|paginas:{','.join(map(str, self.paginas[a:b]))}"
                f"|escala:{self.escala}|v{RENDER_VERSION}")

    def base64(self, a, b):
        """Las páginas paginas[a:b] como PNG en base64, en orden."""
        pedidas = self.paginas[a:b]
        renderizadas = renderizar_paginas(self.ruta, pedidas, self.escala)
        salida = []
        for n in pedidas:
            if n not in renderizadas:
                raise Exception(f"No se pudo convertir la página {n} a imagen.")
            buf = io.BytesIO()
            renderizadas[n].save(buf, format="PNG")
            salida.append(base64.b64encode(buf.getvalue()).decode("utf-8"))
        return salida


def a_base64(imagen_pil, lado_max=LADO_MAX_ENVIO):
    img = imagen_pil.copy()
    img.thumbnail((lado_max, lado_max))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _busca_imagen(p):
    meta = p.get("_imagen")
    return bool(meta and (meta["esperada"] or meta["sospechosa"]))


def _etiqueta(p):
    f = p.get("fuente") or {}
    if f.get("numero") is not None:
        return f"Pregunta {f['numero']}" + (f" (pág. {f['pagina']})" if f.get("pagina") else "")
    return f"«{str(p.get('pregunta', ''))[:40]}…»"


def localizar_imagenes(preguntas, ruta_archivo, llamar_vision, dir_assets=ASSETS_DIR,
                       progreso=None, pausa=0.5):
    """Pasada 2. Añade `imagenes` e `imagen_path` a las preguntas que llevan figura.

    Modifica `preguntas` y devuelve una lista de avisos (texto) para mostrar a la persona.
    Un fallo en una página no detiene las demás.
    """
    avisos = []
    pendientes = [i for i, p in enumerate(preguntas) if _busca_imagen(p)]
    if not pendientes:
        return avisos

    ext = os.path.splitext(ruta_archivo)[1].lower()
    if ext != ".pdf" and ext not in EXT_IMAGEN:
        n = sum(1 for i in pendientes if preguntas[i]["_imagen"]["esperada"])
        if n:
            avisos.append(f"{n} pregunta(s) mencionan una imagen, pero el formato {ext} no permite "
                          "recortarlas: adjúntalas a mano.")
        return avisos

    total = contar_paginas(ruta_archivo)
    por_pagina = defaultdict(list)
    for i in pendientes:
        p = preguntas[i]
        pagina = (p.get("fuente") or {}).get("pagina")
        if pagina is None and total == 1:
            pagina = 1
        if pagina is None or not 1 <= pagina <= total:
            if p["_imagen"]["esperada"]:
                avisos.append(f"{_etiqueta(p)}: lleva imagen pero no se sabe en qué página está; "
                              "adjúntala a mano.")
            continue
        por_pagina[pagina].append(i)

    paginas = sorted(por_pagina)
    imagenes = renderizar_paginas(ruta_archivo, paginas)
    for k, pagina in enumerate(paginas):
        if progreso:
            progreso(f"Buscando imágenes: página {pagina} ({k + 1}/{len(paginas)})...")
        pil = imagenes.get(pagina)
        if pil is None:
            avisos.append(f"Página {pagina}: no se pudo renderizar.")
            continue

        esperadas = [{
            "id": f"p{pagina}-{i}",
            "numero": (preguntas[i].get("fuente") or {}).get("numero"),
            "rol": preguntas[i]["_imagen"]["rol"] or "enunciado",
            "posible": not preguntas[i]["_imagen"]["esperada"],
            "inicio_pregunta": str(preguntas[i].get("pregunta", ""))[:110],
        } for i in por_pagina[pagina]]
        try:
            datos = parsear_json(llamar_vision([a_base64(pil)], prompt_localizacion(esperadas)))
        except Exception as e:
            if es_fatal(e):          # clave mala o modelo retirado: no tiene caso seguir con las demás
                raise
            afectadas = ", ".join(_etiqueta(preguntas[i]) for i in por_pagina[pagina]
                                  if preguntas[i]["_imagen"]["esperada"])
            avisos.append(f"Página {pagina}: la IA no devolvió una respuesta utilizable ({str(e)[:100]})"
                          + (f". Sin imagen: {afectadas}; adjúntalas a mano." if afectadas else "."))
            continue

        if not isinstance(datos, dict):
            datos = {"figuras": datos if isinstance(datos, list) else []}
        figuras = {str(f.get("id")): f for f in datos.get("figuras", []) if isinstance(f, dict)}
        asignadas = []
        for i in por_pagina[pagina]:
            p, meta = preguntas[i], preguntas[i]["_imagen"]
            f = figuras.get(f"p{pagina}-{i}")
            bbox = normalizar_bbox(f.get("bbox") or {}) if f and f.get("encontrada", True) else None
            if bbox is None:
                if meta["esperada"]:
                    avisos.append(f"{_etiqueta(p)}: lleva imagen pero no se encontró o la caja no es "
                                  "válida; adjúntala a mano.")
                continue
            ruta = guardar_recorte(recortar(pil, bbox), dir_assets)
            lista = p.setdefault("imagenes", [])
            if all(img["ruta"] != ruta for img in lista):
                lista.append({"ruta": ruta, "rol": meta["rol"] or "enunciado"})
            p["imagen_path"] = lista[0]["ruta"]
            asignadas.append(bbox)

        for otra in datos.get("otras") or []:
            bbox = normalizar_bbox(otra.get("bbox") or {}) if isinstance(otra, dict) else None
            if bbox and all(_iou(bbox, a) < 0.3 for a in asignadas):
                avisos.append(f"Página {pagina}: hay una figura sin pregunta asignada "
                              f"({str(otra.get('comentario', '')) or 'sin descripción'}).")
        if k < len(paginas) - 1:
            time.sleep(pausa)
    return avisos