# backend/ingesta_guias.py
# ─────────────────────────────────────────────────────────────────────
# Convierte una GUÍA OFICIAL (PDF, TXT/MD o imágenes de sus páginas) en la base de
# conocimiento que usa el tutor (backend/guias.py).
#
#   1. Lee las páginas. PDF con texto → texto directo. Páginas escaneadas o imágenes →
#      las transcribe un modelo con visión (Gemma, Qwen-VL, Gemini…).
#   2. Detecta a qué materia pertenece cada página (por sus títulos, o con rangos manuales).
#   3. La IA lee el texto de cada materia por tramos y lista sus TEMAS con la página donde
#      empiezan y sus puntos clave.
#   4. Corta el texto en fragmentos con su página y los enlaza con el tema.
#   5. Guarda modeloIA/conocimiento/guias/<id>.json
#
# Es REANUDABLE: si se interrumpe (o cancelas) y la vuelves a lanzar con el mismo archivo,
# continúa donde se quedó. Las páginas que se citan son las del PDF (no las impresas).
#
# CLI:  python -m backend.ingesta_guias guia.pdf --universidad UNAM --area FM --anio 2026 \
#           --proveedor local --modelo gemma4:12b [--rangos "Matemáticas=12-60,Física=61-110"]
# ─────────────────────────────────────────────────────────────────────

import argparse
import base64
import hashlib
import io
import json
import os
import re
import sys
from collections import Counter
from typing import Callable, List, Optional

from . import guias, llm
from .reglas_examen import REGLAS, distribucion_oficial, normalizar, resolver_area, resolver_universidad

PAGINA_MIN_CHARS = 80        # menos que esto = página sin texto útil (escaneada)
FRAGMENTO_CHARS = 1800       # tamaño objetivo de cada fragmento
VENTANA_CHARS = 6000         # texto que se le da a la IA por llamada
EXT_IMAGEN = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

TEMAS_IGNORADOS = {
    "indice", "contenido", "presentacion", "introduccion", "instrucciones", "bibliografia", "referencias",
    "ejercicios", "autoevaluacion", "agradecimientos", "prologo", "glosario", "respuestas", "directorio",
}


class IngestaError(Exception):
    """Problema que el usuario puede corregir (archivo sin texto, materia desconocida…)."""


class IngestaCancelada(Exception):
    pass


# ═════════════════════════════════════════════════════════════════════
# Lectura de páginas
# ═════════════════════════════════════════════════════════════════════
def _leer_pdf_texto(ruta: str) -> List[str]:
    try:
        import pdfplumber
        with pdfplumber.open(ruta) as pdf:
            return [(p.extract_text() or "") for p in pdf.pages]
    except ImportError:
        pass
    try:
        from pypdf import PdfReader
        return [(p.extract_text() or "") for p in PdfReader(ruta).pages]
    except ImportError:
        raise IngestaError("Falta una librería para leer PDFs: pip install pdfplumber")


def _lado_max() -> int:
    """Lado mayor (px) de las imágenes que se mandan al modelo. Menos = más rápido y menos atascos."""
    try:
        return max(600, int(os.environ.get("GUIA_IMAGEN_LADO", "1800")))
    except ValueError:
        return 1800


def _renderizar_pagina_pdf(ruta: str, indice: int, lado_max: Optional[int] = None) -> bytes:
    """Página del PDF → JPEG (para transcribirla con visión)."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise IngestaError("Hay páginas escaneadas y falta pypdfium2:  pip install pypdfium2 pillow")
    pdf = pdfium.PdfDocument(ruta)
    try:
        img = pdf[indice].render(scale=2).to_pil().convert("RGB")
    finally:
        pdf.close()
    return _a_jpeg(img, lado_max)


def _a_jpeg(img, lado_max: Optional[int] = None) -> bytes:
    lado_max = lado_max or _lado_max()
    if max(img.size) > lado_max:
        k = lado_max / max(img.size)
        img = img.resize((int(img.width * k), int(img.height * k)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    return buf.getvalue()


PROMPT_TRANSCRIBIR = (
    "Transcribe TODO el texto de esta página de una guía de estudio, tal como aparece y en el mismo orden. "
    "Usa Markdown simple (títulos con #, listas con -). Escribe las fórmulas en LaTeX entre $...$. "
    "Si hay una figura o gráfica, descríbela en una sola línea entre corchetes. "
    "Omite las líneas de puntos (.....), las rayas (-----) y los espacios decorativos: no los copies. "
    "No resumas, no corrijas y no agregues comentarios: devuelve únicamente la transcripción."
)


def colapsar_repeticiones(texto: str) -> str:
    """Puntos, rayas o guiones bajos en cadena (índices, tablas) y líneas idénticas seguidas se reducen:
    son lo que hace que el modelo se atore repitiendo."""
    texto = re.sub(r"([^\w\s])\1{4,}", r"\1\1\1", texto)
    texto = re.sub(r"(?m)^(.{1,80})\n(?:\1\n){3,}", r"\1\n", texto)
    return re.sub(r"(?:\. ){5,}", "... ", texto)


def transcribir_imagen(imagen: bytes, mime: str, proveedor: str, modelo: Optional[str]) -> str:
    r = llm.completar(
        [{"rol": "usuario", "texto": PROMPT_TRANSCRIBIR}], proveedor, modelo,
        temperatura=0.2, max_tokens=3500,          # a 0 el modelo cae más en bucles de repetición
        imagenes=[{"mime": mime, "b64": base64.b64encode(imagen).decode("ascii")}],
    )
    return colapsar_repeticiones(r["texto"])


def _transcribir_pagina(contexto: str, imagen: bytes, proveedor: str, modelo: Optional[str],
                        avisos: list) -> Optional[str]:
    """Transcribe una página. Si el modelo se atora repitiendo (tras sus reintentos) se OMITE esa página con
    un aviso en vez de abortar toda la guía. Cualquier otro error (servidor caído, sin clave…) sí aborta."""
    try:
        return transcribir_imagen(imagen, "image/jpeg", proveedor, modelo)
    except llm.LLMError as e:
        if llm.es_repeticion(e):
            avisos.append(f"{contexto}: el modelo se atoró repitiendo texto y se omitió. "
                          "Prueba con otro modelo o agrégala a mano.")
            return None
        raise IngestaError(f"{contexto}: {e}") from e


def _paginas_virtuales(texto: str, tam: int = 3500) -> List[str]:
    """TXT/MD sin saltos de página: se parte en 'páginas' de ~tam caracteres por párrafos."""
    if "\f" in texto:
        return texto.split("\f")
    paginas, actual = [], ""
    for parrafo in re.split(r"\n\s*\n", texto):
        if actual and len(actual) + len(parrafo) > tam:
            paginas.append(actual)
            actual = ""
        actual += parrafo + "\n\n"
    if actual.strip():
        paginas.append(actual)
    return paginas


def leer_paginas(ruta: str, vision: str, proveedor: str, modelo: Optional[str], progreso: dict,
                 guardar: Callable, cb: Callable, cancelar: Callable, avisos: Optional[list] = None) -> List[str]:
    """
    Devuelve el texto de cada página (índice 0 = página 1).
    vision: "auto" (sólo páginas sin texto) | "siempre" | "nunca"
    """
    ext = os.path.splitext(ruta)[1].lower()
    cache_v = progreso.setdefault("paginas_vision", {})
    avisos = avisos if avisos is not None else []

    # ── Imágenes sueltas o carpeta de imágenes ───────────────────────
    if os.path.isdir(ruta) or ext in EXT_IMAGEN:
        if vision == "nunca":
            raise IngestaError("Las imágenes necesitan un modelo con visión (opción 'nunca' no aplica).")
        if os.path.isdir(ruta):
            archivos = sorted(f for f in os.listdir(ruta) if os.path.splitext(f)[1].lower() in EXT_IMAGEN)
            archivos = [os.path.join(ruta, f) for f in archivos]
        else:
            archivos = [ruta]
        if not archivos:
            raise IngestaError("La carpeta no tiene imágenes (.jpg, .png, .webp).")
        paginas, fallidas = [], 0
        for i, f in enumerate(archivos):
            if cancelar():
                raise IngestaCancelada()
            cb("Leyendo imágenes", i, len(archivos), os.path.basename(f))
            if str(i) not in cache_v:
                from PIL import Image
                with Image.open(f) as im:
                    texto = _transcribir_pagina(f"Imagen «{os.path.basename(f)}»", _a_jpeg(im.convert("RGB")),
                                                proveedor, modelo, avisos)
                if texto is None:
                    fallidas += 1                      # no se guarda: al reanudar se vuelve a intentar
                    paginas.append("")
                    continue
                cache_v[str(i)] = texto
                guardar()
            paginas.append(cache_v[str(i)])
        _verificar_fallidas(fallidas, len(archivos))
        return paginas

    # ── Texto plano ──────────────────────────────────────────────────
    if ext in (".txt", ".md"):
        with open(ruta, "r", encoding="utf-8", errors="replace") as f:
            return _paginas_virtuales(f.read())

    # ── PDF ──────────────────────────────────────────────────────────
    if ext != ".pdf":
        raise IngestaError(f"Formato no soportado: {ext or 'sin extensión'}. Usa PDF, TXT, MD o imágenes.")
    paginas = _leer_pdf_texto(ruta)
    escasas = [i for i, t in enumerate(paginas) if len(t.strip()) < PAGINA_MIN_CHARS]
    if vision == "nunca":
        if len(escasas) > 0.5 * len(paginas):
            raise IngestaError("La mayoría de las páginas no tiene texto (PDF escaneado). Usa visión: 'auto' o 'siempre'.")
        pendientes = []
    else:
        pendientes = list(range(len(paginas))) if vision == "siempre" else escasas
    fallidas = 0
    for n, i in enumerate(pendientes):
        if cancelar():
            raise IngestaCancelada()
        cb("Transcribiendo páginas con visión", n, len(pendientes), f"página {i + 1}")
        if str(i) not in cache_v:
            texto = _transcribir_pagina(f"Página {i + 1}", _renderizar_pagina_pdf(ruta, i), proveedor, modelo, avisos)
            if texto is None:
                fallidas += 1                          # no se guarda: al reanudar se vuelve a intentar
                paginas[i] = ""
                continue
            cache_v[str(i)] = texto
            guardar()
        paginas[i] = cache_v[str(i)]
    _verificar_fallidas(fallidas, len(pendientes))
    return paginas


def _verificar_fallidas(fallidas: int, total: int) -> None:
    if total and fallidas > 0.3 * total:
        raise IngestaError(
            f"El modelo se atoró repitiendo texto en {fallidas} de {total} páginas. Prueba con otro modelo "
            "con visión (o con la nube: gemini) o reduce el tamaño de las imágenes.")


# ═════════════════════════════════════════════════════════════════════
# Limpieza y secciones
# ═════════════════════════════════════════════════════════════════════
def limpiar_paginas(paginas: List[str]) -> List[str]:
    """Une palabras cortadas, quita números de página y encabezados/pies que se repiten."""
    limpias = []
    for t in paginas:
        t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)
        t = re.sub(r"[ \t]+", " ", colapsar_repeticiones(t))
        limpias.append(t.replace("\r", "").strip())
    if len(paginas) >= 5:
        veces = Counter()
        for t in limpias:
            for l in {x.strip() for x in t.split("\n") if 3 <= len(x.strip()) <= 90}:
                veces[normalizar(re.sub(r"\d+", "#", l))] += 1
        repetidas = {l for l, n in veces.items() if n >= max(3, 0.4 * len(paginas))}
        limpias = [
            "\n".join(x for x in t.split("\n") if normalizar(re.sub(r"\d+", "#", x.strip())) not in repetidas)
            for t in limpias
        ]
    return [re.sub(r"(?m)^\s*(?:pagina\s*)?\d{1,4}\s*$", "", t, flags=re.I).strip() for t in limpias]


_NUM_INICIAL = re.compile(r"^\s*(?:\d+[\.\)]|[ivxlc]+[\.\)]|cap[ií]tulo\s+\d+|unidad\s+\d+|materia)\s*[:\-–]?\s*", re.I)


def _materia_en_linea(linea: str, mats: dict) -> Optional[str]:
    if not linea.strip() or len(linea) > 60:
        return None
    return mats.get(normalizar(_NUM_INICIAL.sub("", linea)))


def detectar_secciones(paginas: List[str], materias: List[str]) -> dict:
    """{página(1..n): materia | None} por títulos que sean exactamente el nombre de una materia."""
    mats = {normalizar(m): m for m in materias}
    asignacion, actual = {}, None
    for i, texto in enumerate(paginas, 1):
        encontradas = [m for m in (_materia_en_linea(l, mats) for l in texto.split("\n")) if m]
        if len(set(encontradas)) >= 3:              # índice: nombra todas las materias, no abre ninguna
            asignacion[i] = None
            continue
        if encontradas:
            actual = encontradas[-1]
        asignacion[i] = actual
    return asignacion


def parsear_rangos(texto: str, materias: List[str]) -> dict:
    """'Matemáticas=12-60, Física=61-110' → {'Matemáticas': (12, 60), ...}. Validado contra las materias."""
    if not texto or not texto.strip():
        return {}
    mats = {normalizar(m): m for m in materias}
    rangos = {}
    for trozo in re.split(r"[,;\n]+", texto):
        if not trozo.strip():
            continue
        m = re.match(r"^\s*(.+?)\s*[=:]\s*(\d+)\s*[-–a]\s*(\d+)\s*$", trozo)
        if not m:
            raise IngestaError(f"No entiendo el rango «{trozo.strip()}». Usa: Materia=12-60")
        nombre = mats.get(normalizar(m.group(1)))
        if not nombre:
            raise IngestaError(f"«{m.group(1)}» no es una materia de esta área. Opciones: {sorted(mats.values())}")
        ini, fin = int(m.group(2)), int(m.group(3))
        if ini < 1 or fin < ini:
            raise IngestaError(f"Rango no válido para {nombre}: {ini}-{fin}")
        rangos[nombre] = (ini, fin)
    return rangos


# ═════════════════════════════════════════════════════════════════════
# Temas con la IA
# ═════════════════════════════════════════════════════════════════════
SISTEMA_EXTRACTOR = (
    "Eres un asistente que organiza guías de estudio universitarias. Lees el texto que se te da y "
    "respondes ÚNICAMENTE con JSON válido, sin comentarios ni bloques de código."
)


def _prompt_temas(universidad: str, materia: str, texto: str) -> str:
    return (
        f"Este fragmento pertenece a la guía oficial de estudio de {universidad}, materia «{materia}». "
        "Las marcas [[Página N]] indican en qué página del PDF está cada parte.\n\n"
        "Lista los TEMAS que se enseñan en el fragmento, en el orden en que aparecen. Para cada uno:\n"
        '- "titulo": corto y tal como lo nombra la guía.\n'
        '- "pagina": el N de la marca [[Página N]] donde EMPIEZA el tema.\n'
        '- "puntos": de 2 a 6 subtemas, casos o fórmulas concretas que el texto cubre (frases cortas).\n'
        "Ignora índices, presentaciones, instrucciones del examen, directorios y ejercicios sueltos sin tema. "
        "Si el fragmento solo continúa un tema anterior y no empieza ninguno, devuelve una lista vacía.\n\n"
        'Responde solo así: {"temas": [{"titulo": "...", "pagina": 12, "puntos": ["...", "..."]}]}\n'
        "No uses LaTeX ni símbolos especiales dentro del JSON.\n\n"
        f"TEXTO:\n{texto}"
    )


def _ventanas(paginas_nums: List[int], textos: dict, limite: int) -> List[List[int]]:
    """Agrupa páginas consecutivas del mismo bloque hasta ~limite caracteres por ventana."""
    ventanas, actual, tam = [], [], 0
    for n in paginas_nums:
        t = len(textos[n])
        if actual and tam + t > limite:
            ventanas.append(actual)
            actual, tam = [], 0
        actual.append(n)
        tam += t
    if actual:
        ventanas.append(actual)
    return ventanas


def _limpiar_temas_ia(obj, pag_min: int, pag_max: int) -> List[dict]:
    lista = obj.get("temas") if isinstance(obj, dict) else obj
    if not isinstance(lista, list):
        raise ValueError("el JSON no trae 'temas'")
    salida = []
    for t in lista:
        if not isinstance(t, dict):
            continue
        titulo = re.sub(r"\s+", " ", str(t.get("titulo", "")).strip())[:120]
        if not titulo or normalizar(titulo) in TEMAS_IGNORADOS:
            continue
        try:
            pagina = int(t.get("pagina"))
        except (TypeError, ValueError):
            pagina = pag_min
        pagina = min(max(pagina, pag_min), pag_max)
        puntos = t.get("puntos") if isinstance(t.get("puntos"), list) else []
        puntos = [re.sub(r"\s+", " ", str(p).strip())[:120] for p in puntos if str(p).strip()][:6]
        salida.append({"titulo": titulo, "pagina": pagina, "puntos": puntos})
    return salida


def _fusionar_temas(temas: List[dict], materia: str) -> List[dict]:
    """Une repetidos entre ventanas (mismo título): conserva la página más temprana y junta los puntos."""
    vistos, resultado = {}, []
    for t in temas:
        k = normalizar(t["titulo"])
        if k == normalizar(materia):
            continue
        if k in vistos:
            previo = vistos[k]
            previo["pagina"] = min(previo["pagina"], t["pagina"])
            for p in t["puntos"]:
                if normalizar(p) not in {normalizar(x) for x in previo["puntos"]} and len(previo["puntos"]) < 6:
                    previo["puntos"].append(p)
        else:
            vistos[k] = dict(t, puntos=list(t["puntos"]))
            resultado.append(vistos[k])
    return resultado


# ═════════════════════════════════════════════════════════════════════
# Fragmentos
# ═════════════════════════════════════════════════════════════════════
def _fragmentar(paginas_nums: List[int], textos: dict, objetivo: int = FRAGMENTO_CHARS) -> List[dict]:
    """Corta el texto por párrafos en fragmentos de ~objetivo caracteres, sin cruzar páginas."""
    fragmentos, buf, ini, fin = [], "", None, None

    def cerrar():
        nonlocal buf, ini, fin
        if buf.strip():
            fragmentos.append({"pag_ini": ini, "pag_fin": fin, "texto": buf.strip()})
        buf, ini, fin = "", None, None

    for n in paginas_nums:
        cerrar()          # un fragmento nunca cruza de página: así la cita (pág. N) es exacta y no mezcla temas
        for parrafo in re.split(r"\n\s*\n|\n(?=[#\-\*•] )", textos[n]):
            parrafo = parrafo.strip()
            if not parrafo:
                continue
            while len(parrafo) > objetivo * 1.5:             # párrafo gigante: se parte en una oración
                corte = max(parrafo.rfind(". ", 0, objetivo), parrafo.rfind("\n", 0, objetivo))
                corte = corte if corte > objetivo // 2 else objetivo
                if buf and len(buf) + corte > objetivo * 1.3:
                    cerrar()
                ini = n if ini is None else ini
                fin = n
                buf += parrafo[:corte + 1].strip() + "\n\n"
                parrafo = parrafo[corte + 1:].strip()
            if buf and len(buf) + len(parrafo) > objetivo:
                cerrar()
            ini = n if ini is None else ini
            fin = n
            buf += parrafo + "\n\n"
    cerrar()
    return fragmentos


# ═════════════════════════════════════════════════════════════════════
# Progreso reanudable
# ═════════════════════════════════════════════════════════════════════
def _ruta_progreso(guia_id: str) -> str:
    return os.path.join(guias.GUIAS_DIR, "_progreso", f"{guia_id}.json")


def _huella_entrada(ruta: str, params: dict) -> str:
    h = hashlib.sha1(json.dumps(params, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    if os.path.isdir(ruta):
        for f in sorted(os.listdir(ruta)):
            h.update(f.encode("utf-8"))
            try:
                h.update(str(os.path.getsize(os.path.join(ruta, f))).encode("utf-8"))
            except OSError:
                pass
    else:
        h.update(str(os.path.getsize(ruta)).encode("utf-8"))
        with open(ruta, "rb") as f:
            h.update(f.read(1_000_000))
    return h.hexdigest()


# ═════════════════════════════════════════════════════════════════════
# Proceso completo
# ═════════════════════════════════════════════════════════════════════
def ingerir_guia(
    ruta: str, universidad: str, area: Optional[str], anio: int,
    proveedor: str = "local", modelo: Optional[str] = None,
    rangos: str = "", vision: str = "auto", ventana_chars: int = VENTANA_CHARS,
    materias: Optional[List[str]] = None, titulo: Optional[str] = None,
    progreso_cb: Optional[Callable] = None, cancelar: Optional[Callable] = None,
) -> dict:
    """Devuelve {'guia': resumen, 'avisos': [...], 'ruta': json}. Lanza IngestaError / IngestaCancelada."""
    cb = progreso_cb or (lambda fase, hecho, total, detalle="": None)
    cancelar = cancelar or (lambda: False)
    if vision not in ("auto", "siempre", "nunca"):
        raise IngestaError("vision debe ser 'auto', 'siempre' o 'nunca'.")
    if not os.path.exists(ruta):
        raise IngestaError(f"No existe: {ruta}")

    # ── Universidad, área y materias ─────────────────────────────────
    uni_key = resolver_universidad(universidad)
    area_key = resolver_area(uni_key, area) if uni_key else None
    if uni_key and area_key:
        lista_materias = [m for m, c in distribucion_oficial(REGLAS[uni_key][area_key]).items() if c > 0]
    elif materias:
        uni_key, area_key = universidad.strip(), (area or "").strip()
        lista_materias = list(materias)
    else:
        raise IngestaError(
            f"No hay reglas oficiales para «{universidad}»{' / ' + area if area else ''}, así que no sé qué "
            "materias tiene. Agrégalas a reglas_universidades.json o indícalas con materias=[…].")
    rangos_man = parsear_rangos(rangos, lista_materias)

    guia_id = guias.id_guia(uni_key, area_key or "", anio)
    huella = _huella_entrada(ruta, {"u": uni_key, "a": area_key, "anio": anio, "p": proveedor, "m": modelo,
                                    "r": rangos, "v": vision, "w": ventana_chars})

    # ── Progreso ─────────────────────────────────────────────────────
    ruta_prog = _ruta_progreso(guia_id)
    progreso = {}
    try:
        with open(ruta_prog, "r", encoding="utf-8") as f:
            previo = json.load(f)
        if previo.get("huella_entrada") == huella:
            progreso = previo
    except (OSError, json.JSONDecodeError):
        pass
    progreso["huella_entrada"] = huella
    progreso.setdefault("ventanas", {})

    def guardar_progreso():
        os.makedirs(os.path.dirname(ruta_prog), exist_ok=True)
        tmp = ruta_prog + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(progreso, f, ensure_ascii=False)
        os.replace(tmp, ruta_prog)

    avisos = []

    # ── 1) Páginas ───────────────────────────────────────────────────
    crudas = leer_paginas(ruta, vision, proveedor, modelo, progreso, guardar_progreso, cb, cancelar, avisos)
    paginas = limpiar_paginas(crudas)
    con_texto = sum(1 for t in paginas if len(t) >= PAGINA_MIN_CHARS)
    if con_texto < max(1, int(0.3 * len(paginas))):
        raise IngestaError(
            "Casi ninguna página tiene texto. Si es un PDF escaneado, usa visión (vision='auto' o 'siempre') "
            "con un modelo que la soporte, por ejemplo gemma4:12b.")
    textos = {i: t for i, t in enumerate(paginas, 1)}

    # ── 2) Materia de cada página ────────────────────────────────────
    cb("Detectando materias", 0, 1, "")
    # Se detecta sobre el texto SIN limpiar: un título repetido en cada página no debe borrarse como "encabezado".
    asignacion = detectar_secciones([t.replace("\r", "") for t in crudas], lista_materias)
    for materia, (ini, fin) in rangos_man.items():              # los rangos manuales mandan
        for p in range(ini, min(fin, len(paginas)) + 1):
            asignacion[p] = materia
    por_materia = {m: [p for p, x in asignacion.items() if x == m and textos[p]] for m in lista_materias}
    for m in lista_materias:
        if not por_materia[m]:
            avisos.append(f"No encontré la sección de «{m}». Indícala con rangos: «{m}=pág_inicial-pág_final».")

    # ── 3) Temas por materia (IA) ────────────────────────────────────
    trabajo = []
    for m in lista_materias:
        for w, nums in enumerate(_ventanas(por_materia[m], textos, ventana_chars)):
            trabajo.append((m, w, nums))
    materias_out, fragmentos_out = [], []
    temas_por_materia = {m: [] for m in lista_materias}
    for n, (m, w, nums) in enumerate(trabajo):
        if cancelar():
            raise IngestaCancelada()
        cb("Extrayendo temas con IA", n, len(trabajo), f"{m} (tramo {w + 1})")
        clave = f"{m}|{w}"
        if clave not in progreso["ventanas"]:
            texto = "\n\n".join(f"[[Página {p}]]\n{textos[p]}" for p in nums)
            temas, ultimo_error = None, None
            for intento in range(2):
                extra = "" if intento == 0 else "\n\nIMPORTANTE: responde SOLO el JSON."
                try:
                    r = llm.completar([{"rol": "usuario", "texto": _prompt_temas(uni_key, m, texto) + extra}],
                                      proveedor, modelo, SISTEMA_EXTRACTOR, temperatura=0.1, max_tokens=1500)
                    temas = _limpiar_temas_ia(llm.extraer_json(r["texto"]), nums[0], nums[-1])
                    break
                except ValueError as e:
                    ultimo_error = e
                except llm.LLMError as e:
                    if not llm.es_repeticion(e):
                        raise IngestaError(f"{m}, páginas {nums[0]}–{nums[-1]}: {e}") from e
                    ultimo_error = "el modelo se atoró repitiendo texto"
                    break
            if temas is None:
                avisos.append(f"{m}, páginas {nums[0]}–{nums[-1]}: la IA no devolvió temas válidos ({ultimo_error}).")
                temas = []
                temas_por_materia[m].extend(temas)
                continue                                # no se guarda: al reanudar se vuelve a intentar
            progreso["ventanas"][clave] = temas
            guardar_progreso()
        temas_por_materia[m].extend(progreso["ventanas"][clave])

    # ── 4) Temario final + fragmentos ────────────────────────────────
    cb("Armando la guía", 0, 1, "")
    for m in lista_materias:
        nums = por_materia[m]
        if not nums:
            continue
        temas = _fusionar_temas(temas_por_materia[m], m)
        temas.sort(key=lambda t: t["pagina"])
        if not temas:
            avisos.append(f"«{m}»: la IA no encontró temas; se guardó como un solo tema «{m}».")
            temas = [{"titulo": m, "pagina": nums[0], "puntos": []}]
        for i, t in enumerate(temas, 1):
            t["id"] = f"t{i:02d}"
            t["pag_ini"] = t.pop("pagina")
            t["descripcion"] = "; ".join(t["puntos"][:3])
        for i, t in enumerate(temas):
            siguientes = [x["pag_ini"] for x in temas[i + 1:] if x["pag_ini"] > t["pag_ini"]]
            t["pag_fin"] = (siguientes[0] - 1) if siguientes else nums[-1]
            t["pag_fin"] = max(t["pag_fin"], t["pag_ini"])
        materias_out.append({"materia": m, "temas": temas})

        for frag in _fragmentar(nums, textos):
            dueno = [t for t in temas if t["pag_ini"] <= frag["pag_ini"]]
            tema_id = None
            if dueno:                                       # el último tema iniciado; empate en página: el primero
                mejor = max(t["pag_ini"] for t in dueno)
                tema_id = next(t["id"] for t in temas if t["pag_ini"] == mejor)
            fragmentos_out.append({"materia": m, "tema_id": tema_id, **frag})
    for i, f in enumerate(fragmentos_out, 1):
        f["id"] = f"f{i:04d}"
    if not materias_out:
        raise IngestaError("No se pudo asignar ninguna página a las materias. Revisa los títulos o usa rangos.")

    area_corta = re.sub(r"^\s*[ÁáAa]rea\s*(\d+)\s*:.*$", r"Área \1", area_key or "") or (area_key or "")
    guia = {
        "id": guia_id,
        "titulo": titulo or f"Guía oficial {uni_key} {area_corta} {anio}".replace("  ", " ").strip(),
        "universidad": uni_key, "area": area_key or "", "anio": anio,
        "origen": {"archivo": os.path.basename(ruta.rstrip("/\\")), "paginas": len(paginas)},
        "materias": materias_out, "fragmentos": fragmentos_out,
    }
    destino = guias.guardar_guia(guia)
    try:
        os.remove(ruta_prog)
    except OSError:
        pass
    cb("Listo", 1, 1, guia["titulo"])
    return {"guia": guias.resumen(guias.cargar_guia(guia_id)), "avisos": avisos, "ruta": destino}


# ═════════════════════════════════════════════════════════════════════
# CLI
# ═════════════════════════════════════════════════════════════════════
def _main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Convierte una guía oficial en conocimiento para el tutor.")
    ap.add_argument("archivo", help="PDF, TXT/MD o carpeta de imágenes")
    ap.add_argument("--universidad", required=True)
    ap.add_argument("--area", default=None, help="código (FM, BCS…) o nombre del área")
    ap.add_argument("--anio", type=int, required=True)
    ap.add_argument("--proveedor", default="local", choices=sorted(llm.PROVEEDORES))
    ap.add_argument("--modelo", default=None)
    ap.add_argument("--rangos", default="", help='Ej. "Matemáticas=12-60,Física=61-110" (páginas del PDF)')
    ap.add_argument("--vision", default="auto", choices=["auto", "siempre", "nunca"])
    ap.add_argument("--ventana", type=int, default=VENTANA_CHARS, help="caracteres por llamada a la IA")
    a = ap.parse_args(argv)

    def cb(fase, hecho, total, detalle=""):
        print(f"\r{fase}: {hecho}/{total} {detalle}".ljust(100), end="", flush=True)

    try:
        r = ingerir_guia(a.archivo, a.universidad, a.area, a.anio, a.proveedor, a.modelo,
                         a.rangos, a.vision, a.ventana, progreso_cb=cb)
    except (IngestaError, llm.LLMError) as e:
        print(f"\n✗ {e}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrumpido. Vuelve a ejecutar el mismo comando para continuar.")
        return 130
    print(f"\n✓ {r['guia']['titulo']}: {len(r['guia']['materias'])} materias, "
          f"{sum(m['temas'] for m in r['guia']['materias'])} temas, {r['guia']['fragmentos']} fragmentos")
    for aviso in r["avisos"]:
        print("  ⚠", aviso)
    print("  →", r["ruta"])
    return 0


if __name__ == "__main__":
    sys.exit(_main())