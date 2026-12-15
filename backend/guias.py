# backend/guias.py
# ─────────────────────────────────────────────────────────────────────
# Base de conocimiento con las GUÍAS OFICIALES de las universidades.
#
# Cada guía es un JSON en modeloIA/conocimiento/guias/<id>.json:
#   {
#     "version": 1, "id": "unam-area-1-2026", "titulo": "...",
#     "universidad": "UNAM",                         # llave de reglas_universidades.json
#     "area": "Area 1: Ciencias Físico-Matemáticas…", # llave de área ("" = todas las áreas)
#     "anio": 2026, "origen": {"archivo": "guia.pdf", "paginas": 212},
#     "materias": [{"materia": "Matemáticas",
#                   "temas": [{"id": "t01", "titulo": "...", "descripcion": "...",
#                              "puntos": ["..."], "pag_ini": 45, "pag_fin": 52}]}],
#     "fragmentos": [{"id": "f0001", "materia": "Matemáticas", "tema_id": "t01",
#                     "pag_ini": 45, "pag_fin": 46, "texto": "..."}],
#     "huella": "<sha1 del contenido>"
#   }
#
# Lo escribe backend/ingesta_guias.py; aquí sólo se guarda, se busca y se recupera
# el material que el tutor usa para explicar. Sin dependencias externas.
# ─────────────────────────────────────────────────────────────────────

import hashlib
import json
import math
import os
import re
import threading
from collections import Counter
from typing import Optional

from .reglas_examen import normalizar

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIAS_DIR = os.path.join(PROJECT_ROOT, "modeloIA", "conocimiento", "guias")

_ID_OK = re.compile(r"^[a-z0-9][a-z0-9\-]{0,80}$")
_CACHE: dict = {}                 # ruta -> (mtime, guia)
_LOCK = threading.Lock()

_STOP = set("""de la el en y a los las del un una unos unas que se por con para es al lo como mas pero sus
le ya o este si porque esta entre cuando muy sin sobre tambien me hasta hay donde quien desde todo nos
durante todos uno les ni contra otros ese eso ante ellos e esto mi antes algunos que unos yo otro otras
otra el tanto esa estos mucho quienes nada muchos cual poco ella estar estas algunas algo nosotros son
ser puede pueden tiene tienen cada seran sera segun""".split())


# ── Utilidades ───────────────────────────────────────────────────────
def id_guia(universidad: str, area: str, anio: int) -> str:
    """'UNAM' + 'Area 1: Ciencias…' + 2026 → 'unam-area-1-2026'."""
    area_corta = area.split(":")[0] if ":" in area else area
    base = f"{normalizar(universidad)} {normalizar(area_corta)} {anio}".strip()
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:80]


def calcular_huella(guia: dict) -> str:
    """Identifica el contenido: si se vuelve a ingerir la guía, las lecciones guardadas se renuevan."""
    base = json.dumps({k: guia.get(k) for k in ("materias", "fragmentos")}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def _ruta(guia_id: str) -> str:
    if not _ID_OK.match(guia_id or ""):
        raise ValueError(f"Identificador de guía no válido: {guia_id!r}")
    return os.path.join(GUIAS_DIR, f"{guia_id}.json")


# ── Guardar / cargar / listar ────────────────────────────────────────
def guardar_guia(guia: dict) -> str:
    """Escritura atómica. Calcula la huella. Devuelve la ruta."""
    guia = dict(guia)
    guia["version"] = 1
    guia["huella"] = calcular_huella(guia)
    ruta = _ruta(guia["id"])
    os.makedirs(GUIAS_DIR, exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(guia, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)
    with _LOCK:
        _CACHE.pop(ruta, None)
    return ruta


def cargar_guia(guia_id: str) -> Optional[dict]:
    try:
        ruta = _ruta(guia_id)
        mtime = os.path.getmtime(ruta)
    except (ValueError, OSError):
        return None
    with _LOCK:
        hit = _CACHE.get(ruta)
        if hit and hit[0] == mtime:
            return hit[1]
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            guia = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    with _LOCK:
        _CACHE[ruta] = (mtime, guia)
    return guia


def eliminar_guia(guia_id: str) -> bool:
    try:
        ruta = _ruta(guia_id)
        os.remove(ruta)
    except (ValueError, OSError):
        return False
    with _LOCK:
        _CACHE.pop(ruta, None)
    return True


def resumen(guia: dict) -> dict:
    """Metadatos ligeros (sin el texto) para mostrar en listas y en la API."""
    return {
        "id": guia.get("id"), "titulo": guia.get("titulo"), "universidad": guia.get("universidad"),
        "area": guia.get("area"), "anio": guia.get("anio"),
        "paginas": (guia.get("origen") or {}).get("paginas"),
        "huella": guia.get("huella"),
        "materias": [{"materia": m["materia"], "temas": len(m.get("temas", []))} for m in guia.get("materias", [])],
        "fragmentos": len(guia.get("fragmentos", [])),
    }


def listar_guias() -> list:
    if not os.path.isdir(GUIAS_DIR):
        return []
    salida = []
    for nombre in sorted(os.listdir(GUIAS_DIR)):
        if nombre.endswith(".json"):
            g = cargar_guia(nombre[:-5])
            if g:
                salida.append(g)
    return salida


def guia_para(uni_key: Optional[str], area_key: Optional[str]) -> Optional[dict]:
    """La guía más reciente que corresponde a esa universidad y área (o a todas sus áreas)."""
    if not uni_key:
        return None
    u, a = normalizar(uni_key), normalizar(area_key)
    candidatas = []
    for g in listar_guias():
        if normalizar(g.get("universidad")) != u:
            continue
        ga = normalizar(g.get("area"))
        if ga in ("", "todas") or (a and ga == a):
            candidatas.append(g)
    if not candidatas:
        return None
    return max(candidatas, key=lambda g: (g.get("anio") or 0, g.get("id") or ""))


# ── Temario ──────────────────────────────────────────────────────────
def temario_materia(guia: dict, materia: str) -> list:
    m = normalizar(materia)
    for bloque in guia.get("materias", []):
        if normalizar(bloque["materia"]) == m:
            return [dict(t) for t in bloque.get("temas", [])]
    return []


def tema_de(guia: dict, materia: Optional[str], titulo: str) -> Optional[dict]:
    t = normalizar(titulo)
    bloques = [b for b in guia.get("materias", []) if not materia or normalizar(b["materia"]) == normalizar(materia)]
    for b in bloques:
        for tema in b.get("temas", []):
            if normalizar(tema["titulo"]) == t:
                return tema
    return None


# ── Búsqueda BM25 ────────────────────────────────────────────────────
def _tokens(texto: str) -> list:
    return [w for w in normalizar(texto).split() if len(w) > 2 and w not in _STOP]


def _bm25(consulta: str, docs: list, k1: float = 1.5, b: float = 0.75) -> list:
    """Puntaje BM25 de cada documento (lista de str) para la consulta."""
    q = set(_tokens(consulta))
    toks = [Counter(_tokens(d)) for d in docs]
    n = len(docs)
    if not q or not n:
        return [0.0] * n
    largos = [sum(c.values()) for c in toks]
    prom = (sum(largos) / n) or 1.0
    df = {w: sum(1 for c in toks if w in c) for w in q}
    puntajes = []
    for c, largo in zip(toks, largos):
        s = 0.0
        for w in q:
            f = c.get(w, 0)
            if not f:
                continue
            idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * largo / prom))
        puntajes.append(s)
    return puntajes


# ── Contexto para el tutor ───────────────────────────────────────────
def _max_chars() -> int:
    try:
        return max(1000, int(os.environ.get("GUIA_MAX_CHARS", "9000")))
    except ValueError:
        return 9000


def _armar(guia: dict, frags: list, max_chars: int) -> Optional[dict]:
    """Recorta al presupuesto de caracteres y resume las páginas citadas."""
    elegidos, total = [], 0
    for f in frags:
        if total + len(f["texto"]) > max_chars and elegidos:
            break
        elegidos.append({"texto": f["texto"][:max_chars], "pag_ini": f["pag_ini"], "pag_fin": f["pag_fin"]})
        total += len(f["texto"])
    if not elegidos:
        return None
    ini = min(f["pag_ini"] for f in elegidos)
    fin = max(f["pag_fin"] for f in elegidos)
    return {
        "fragmentos": elegidos,
        "paginas": f"{ini}" if ini == fin else f"{ini}–{fin}",
        "titulo": guia.get("titulo"), "guia_id": guia.get("id"), "huella": guia.get("huella"),
    }


def _candidatos(guia: dict, materia: Optional[str]) -> list:
    m = normalizar(materia) if materia else None
    return [f for f in guia.get("fragmentos", []) if not m or normalizar(f.get("materia")) == m]


def contexto_leccion(guia: dict, materia: Optional[str], tema: str, puntos: Optional[list] = None,
                     max_chars: Optional[int] = None) -> Optional[dict]:
    """
    Material de la guía para explicar un tema. Si el tema está en el temario de la guía se usan sus
    fragmentos (en orden de páginas); si es un tema escrito a mano se busca por palabras (BM25).
    Devuelve None si la guía no tiene material sobre eso.
    """
    max_chars = max_chars or _max_chars()
    candidatos = _candidatos(guia, materia)
    t = tema_de(guia, materia, tema)
    if t:
        propios = sorted((f for f in candidatos if f.get("tema_id") == t["id"]), key=lambda f: f["pag_ini"])
        if propios:
            return _armar(guia, propios, max_chars)
    consulta = " ".join([tema] + list(puntos or (t or {}).get("puntos", [])))
    return _buscar(guia, candidatos, consulta, max_chars)


def contexto_consulta(guia: dict, materia: Optional[str], consulta: str,
                      max_chars: Optional[int] = None) -> Optional[dict]:
    """Material de la guía relacionado con una pregunta del alumno (para el chat)."""
    return _buscar(guia, _candidatos(guia, materia), consulta, max_chars or _max_chars() // 2)


def _buscar(guia: dict, candidatos: list, consulta: str, max_chars: int, k: int = 6) -> Optional[dict]:
    if not candidatos:
        return None
    puntajes = _bm25(consulta, [f["texto"] for f in candidatos])
    mejores = sorted(zip(puntajes, range(len(candidatos))), reverse=True)[:k]
    mejores = [(p, i) for p, i in mejores if p > 0]
    if not mejores:
        return None
    # Sólo lo que se acerca al mejor resultado; luego se ordena por página para que se lea en orden.
    tope = mejores[0][0]
    elegidos = [candidatos[i] for p, i in mejores if p >= 0.4 * tope]
    elegidos.sort(key=lambda f: (f["pag_ini"], f["id"]))
    return _armar(guia, elegidos, max_chars)


def formatear_para_prompt(ctx: dict) -> str:
    """Texto listo para pegar en el prompt, con la página de cada fragmento."""
    partes = []
    for f in ctx["fragmentos"]:
        pag = f["pag_ini"] if f["pag_ini"] == f["pag_fin"] else f"{f['pag_ini']}–{f['pag_fin']}"
        partes.append(f"[Guía, pág. {pag}]\n{f['texto']}")
    return "\n\n".join(partes)