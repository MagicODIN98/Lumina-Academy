# backend/tutor.py
# ─────────────────────────────────────────────────────────────────────
# Modo Tutor — Fase 1 (fuente "libre": la IA explica sin guía oficial).
#
#   GET  /tutor/proveedores   proveedores de IA y su estado (incluye modelos locales)
#   GET  /tutor/materias      materias y peso del examen según las reglas oficiales
#   POST /tutor/temario       temas de una materia (la IA lo arma y se guarda)
#   POST /tutor/plan          plan de estudio: curso completo o una materia
#   POST /tutor/leccion       lección de un tema + preguntas de práctica del dataset
#   POST /tutor/chat          conversación con el tutor
#
# La fuente de contenido está aislada en `_contexto_fuente` para que en la
# Fase 2 se enchufen las guías oficiales sin tocar el resto.
# ─────────────────────────────────────────────────────────────────────

import hashlib
import json
import os
import random
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Callable, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import guias, llm
from .reglas_examen import (
    REGLAS, distribucion_oficial, materia_de, normalizar,
    resolver_area, resolver_universidad,
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(PROJECT_ROOT, "modeloIA", "conocimiento", "cache_tutor")

AVISO_LIBRE = (
    "Contenido generado por IA sin guía oficial: puede contener errores o no coincidir "
    "exactamente con el temario de este año. Verifícalo con la guía de tu universidad."
)
SECCIONES_LECCION = ["Objetivo", "Explicación", "Ejemplos resueltos", "Errores comunes", "Resumen"]

VERSION_LECCION = 3     # súbela cuando cambies el prompt: las lecciones guardadas se regeneran
VERSION_TEMARIO = 2     # v2: cada tema trae "puntos" clave
MAX_MENSAJES_CHAT = 12
MAX_CHARS_MENSAJE = 2000


# ═════════════════════════════════════════════════════════════════════
# Límite de uso (protege las claves del servidor mientras no haya login)
# ═════════════════════════════════════════════════════════════════════
_LLAMADAS = defaultdict(deque)
_LOCK = threading.Lock()


def _limitar(request: Request, proveedor: str) -> None:
    """Máx. TUTOR_LIMITE_HORA llamadas a IA en la nube por IP y hora. La IA local no cuenta."""
    if llm.PROVEEDORES.get(proveedor, {}).get("local"):
        return
    try:
        limite = int(os.environ.get("TUTOR_LIMITE_HORA", "60"))
    except ValueError:
        limite = 60
    ip = request.client.host if request.client else "?"
    ahora = time.time()
    with _LOCK:
        cola = _LLAMADAS[ip]
        while cola and ahora - cola[0] > 3600:
            cola.popleft()
        if len(cola) >= limite:
            raise HTTPException(429, f"Límite de {limite} consultas por hora alcanzado. Intenta más tarde.")
        cola.append(ahora)


# ═════════════════════════════════════════════════════════════════════
# Caché en disco (cada lección/temario se genera una sola vez)
# ═════════════════════════════════════════════════════════════════════
def _ruta_cache(tipo: str, clave: dict) -> str:
    huella = hashlib.sha1(json.dumps(clave, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]
    return os.path.join(CACHE_DIR, tipo, f"{huella}.json")


def _leer_cache(tipo: str, clave: dict) -> Optional[dict]:
    ruta = _ruta_cache(tipo, clave)
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _guardar_cache(tipo: str, clave: dict, datos: dict, proveedor: str, modelo: str) -> None:
    ruta = _ruta_cache(tipo, clave)
    try:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({
                "clave": clave, "proveedor": proveedor, "modelo": modelo,
                "creado": datetime.now(timezone.utc).isoformat(), "datos": datos,
            }, f, ensure_ascii=False, indent=2)
        os.replace(tmp, ruta)          # escritura atómica
    except OSError as e:
        print(f"⚠️  No se pudo guardar la caché del tutor: {e}")


def _clave_temario(ctx: dict, materia: str) -> dict:
    return {"v": VERSION_TEMARIO, "fuente": "libre", "uni": ctx["universidad"], "area": ctx["area"],
            "materia": normalizar(materia)}


def _clave_leccion(ctx: dict, materia: Optional[str], tema: str, puntos: list, fuente: str = "libre") -> dict:
    return {"v": VERSION_LECCION, "fuente": fuente, "uni": ctx["universidad"], "area": ctx["area"],
            "materia": normalizar(materia or ""), "tema": normalizar(tema),
            "puntos": [normalizar(p) for p in puntos]}


def _puntos_de_temario(ctx: dict, materia: Optional[str], tema: str) -> list:
    """Puntos clave del tema si ya existe el temario de la materia en caché."""
    if not materia:
        return []
    c = _leer_cache("temario", _clave_temario(ctx, materia))
    if not c:
        return []
    t_norm = normalizar(tema)
    for t in c["datos"].get("temas", []):
        if normalizar(t.get("titulo")) == t_norm:
            return list(t.get("puntos", []))
    return []


# ═════════════════════════════════════════════════════════════════════
# Contexto de universidad / área / materias
# ═════════════════════════════════════════════════════════════════════
def _contexto_area(universidad: str, area: Optional[str]) -> dict:
    uni_key = resolver_universidad(universidad)
    area_key = resolver_area(uni_key, area) if uni_key else None
    if uni_key and area_key:
        dist = distribucion_oficial(REGLAS[uni_key][area_key])
        total = sum(dist.values())
        materias = [
            {"materia": m, "reactivos": c, "peso_pct": round(100 * c / total, 1)}
            for m, c in sorted(dist.items(), key=lambda t: -t[1]) if c > 0
        ] if total else []
        return {"reglas_aplicadas": True, "universidad": uni_key, "area": area_key,
                "total_reactivos": total, "materias": materias}
    return {"reglas_aplicadas": False, "universidad": universidad.strip(),
            "area": (area or "").strip(), "total_reactivos": None, "materias": []}


def _resolver_materia(ctx: dict, materia: Optional[str]) -> Optional[dict]:
    """Con reglas, la materia debe ser una de las del área. Sin reglas se acepta texto libre."""
    if not materia:
        return None
    if not ctx["reglas_aplicadas"]:
        return {"materia": materia.strip(), "reactivos": None, "peso_pct": None}
    m = normalizar(materia)
    for info in ctx["materias"]:
        if normalizar(info["materia"]) == m:
            return info
    validas = [i["materia"] for i in ctx["materias"]]
    raise HTTPException(400, f"'{materia}' no es una materia de {ctx['universidad']} – {ctx['area']}. Opciones: {validas}")


def _nombre_area(ctx: dict) -> str:
    return re.sub(r"^\s*[ÁA]rea\s*\d+\s*:\s*", "", ctx["area"], flags=re.I) or ctx["area"]


# ═════════════════════════════════════════════════════════════════════
# Fuente de contenido (Fase 2: aquí entran las guías oficiales)
# ═════════════════════════════════════════════════════════════════════
def _guia_de(ctx: dict, fuente: str) -> Optional[dict]:
    """Guía oficial a usar. 'guia' sin ninguna cargada es un error; 'auto' cae a la IA libre."""
    if fuente == "libre":
        return None
    g = guias.guia_para(ctx["universidad"], ctx["area"] or None)
    if g is None and fuente == "guia":
        raise HTTPException(400, f"No hay una guía oficial cargada para {ctx['universidad']}"
                                 f"{' – ' + ctx['area'] if ctx['area'] else ''}. Cárgala desde creador_dataset "
                                 "(pestaña Guías) o usa la fuente 'libre'.")
    return g


def _aviso_guia(guia: dict, paginas: Optional[str] = None) -> str:
    donde = f", págs. {paginas} del PDF" if paginas else ""
    return f"Basado en «{guia['titulo']}»{donde}. Contrasta siempre con tu guía impresa."


def _etiqueta_guia(guia: dict) -> str:
    """Identifica la guía y su contenido: si se vuelve a cargar, las lecciones guardadas se renuevan."""
    return f"guia:{guia['id']}:{(guia.get('huella') or '')[:10]}"


def _resumen_guia(guia: dict) -> dict:
    return {"id": guia["id"], "titulo": guia["titulo"], "anio": guia.get("anio"),
            "paginas": (guia.get("origen") or {}).get("paginas"),
            "materias": [m["materia"] for m in guia.get("materias", [])]}


def _contexto_fuente(ctx: dict, materia: Optional[str], tema: str, guia: Optional[dict],
                     puntos: list, estricta: bool = False) -> dict:
    """De dónde sale el contenido de la lección: fragmentos de la guía oficial o la IA libre."""
    libre = {"fuente": "libre", "texto": "", "aviso": AVISO_LIBRE, "paginas": None, "guia": None,
             "etiqueta": "libre"}
    if not guia:
        return libre
    c = guias.contexto_leccion(guia, materia, tema, puntos)
    if not c:
        if estricta:
            raise HTTPException(404, f"La guía «{guia['titulo']}» no tiene material sobre «{tema}».")
        return {**libre, "aviso": AVISO_LIBRE + f" (La guía «{guia['titulo']}» no cubre este tema.)"}
    return {"fuente": "guia", "texto": guias.formatear_para_prompt(c), "aviso": _aviso_guia(guia, c["paginas"]),
            "paginas": c["paginas"], "guia": _resumen_guia(guia), "etiqueta": _etiqueta_guia(guia)}


# ═════════════════════════════════════════════════════════════════════
# Prompts
# ═════════════════════════════════════════════════════════════════════
SISTEMA_PROFESOR = (
    "Eres un profesor experto en preparar alumnos mexicanos para el examen de admisión universitario. "
    "Respondes siempre en español de México, con claridad, rigor y un tono cercano. "
    "Si no estás seguro de un dato, lo dices; no inventas información oficial del examen."
)


def _linea_examen(ctx: dict) -> str:
    uni = ctx["universidad"]
    return f"{uni} (área: {_nombre_area(ctx)})" if ctx["area"] else uni


def _prompt_temario(ctx: dict, info: dict) -> str:
    peso = ""
    if info.get("reactivos") and ctx.get("total_reactivos"):
        peso = f"En ese examen la materia pesa {info['reactivos']} de {ctx['total_reactivos']} reactivos. "
    return (
        f"Arma el temario de estudio de la materia «{info['materia']}» para el examen de admisión de "
        f"{_linea_examen(ctx)}. {peso}\n"
        "Incluye de 6 a 12 temas, en el orden lógico en que conviene aprenderlos (de lo básico a lo avanzado), "
        "al nivel de bachillerato en México y enfocados en lo que suele evaluarse en ese examen.\n"
        "Responde ÚNICAMENTE con JSON válido, sin texto adicional ni bloques de código, con esta forma exacta:\n"
        '{"temas": [{"titulo": "título corto del tema", "descripcion": "una frase sobre qué se aprende", '
        '"puntos": ["caso, tipo, fórmula o subtema concreto", "otro"]}]}\n'
        "En «puntos» pon de 3 a 6 frases cortas con los casos, tipos, fórmulas o subtemas concretos que el alumno "
        "debe dominar en ese tema, sin dejar fuera los estándar.\n"
        "No uses fórmulas ni símbolos especiales dentro del JSON."
    )


def _prompt_leccion(ctx: dict, materia: Optional[str], tema: str, fuente: dict, puntos: Optional[list] = None) -> str:
    materia_txt = f" de la materia «{materia}»" if materia else ""
    apoyo, reglas_guia = "", ""
    if fuente.get("texto"):
        apoyo = (f"\nMATERIAL OFICIAL (fragmentos de la guía «{fuente['guia']['titulo']}», cada uno con su página):\n"
                 + fuente["texto"] + "\n")
        reglas_guia = (
            "- Basa la explicación en el MATERIAL OFICIAL: no lo contradigas ni agregues datos que no estén en él. "
            "Cita la página entre paréntesis, por ejemplo (pág. 45), en lo que provenga de ahí. Si el material no "
            "cubre algún punto de la lista, dilo en una línea al final de «Explicación» en vez de inventarlo. "
            "Los ejemplos resueltos pueden ser nuevos, pero deben seguir los métodos del material.\n")
    if puntos:
        cobertura = (
            "- En «Explicación» desarrolla, uno por uno y en este orden, EXACTAMENTE estos puntos, cada uno con su "
            "propio subtítulo ###. No agregues casos que no estén en la lista ni inventes otros:\n"
            + "\n".join(f"  {i}. {p}" for i, p in enumerate(puntos, 1)) + "\n"
        )
    else:
        cobertura = (
            "- Cubre TODOS los casos, tipos o fórmulas estándar que abarca el tema y que suelen evaluarse en el "
            "examen; si el tema tiene varios, preséntalos en orden y no omitas los más frecuentes. "
            "No inventes casos que no existan.\n"
        )
    return (
        f"Prepara una lección completa sobre «{tema}»{materia_txt} para un alumno que se prepara para el "
        f"examen de admisión de {_linea_examen(ctx)}.{apoyo}\n"
        "Usa EXACTAMENTE estos encabezados de Markdown, en este orden:\n"
        + "\n".join(f"## {s}" for s in SECCIONES_LECCION) + "\n\n"
        "Reglas:\n"
        "- Empieza la explicación con una definición precisa del concepto (sin vaguedades) y después desarróllalo.\n"
        + cobertura + reglas_guia +
        "- Explica desde cero, con analogías o casos concretos cuando ayuden. Nivel bachillerato.\n"
        "- En «Ejemplos resueltos» incluye 2 ejemplos al estilo de reactivo de opción múltiple: enunciado, "
        "opciones A) B) C) D) y la solución paso a paso indicando cuál es la correcta. Comprueba cada "
        "operación antes de escribirla: un ejemplo con una cuenta mal hecha es peor que no tener ejemplo.\n"
        "- Escribe las fórmulas en LaTeX entre signos de pesos: $...$ en línea y $$...$$ en bloque.\n"
        "- No afirmes qué tan frecuente es algo en el examen ni inventes datos oficiales; enfócate en enseñar.\n"
        "- Máximo unas 900 palabras. No agregues introducción ni despedida fuera de las secciones."
    )


def _sistema_chat(ctx: dict, materia: Optional[str], tema: Optional[str], material: Optional[str] = None) -> str:
    contexto = [f"Examen objetivo: {_linea_examen(ctx)}."]
    if materia:
        contexto.append(f"Materia: {materia}.")
    if tema:
        contexto.append(f"Tema que estudia ahora: {tema}.")
    return (
        "Eres «Maestro Lumina», el tutor de IA de Lumina Academy, una plataforma que prepara alumnos para "
        "el examen de admisión universitario.\n" + " ".join(contexto) + "\n"
        "Cómo enseñas:\n"
        "- Español de México, claro, amable y breve (unas 200 palabras como máximo, salvo que pidan más).\n"
        "- Explica por pasos y con un ejemplo. Usa LaTeX entre $...$ para las fórmulas.\n"
        "- Si el alumno trae un problema, guíalo con pistas y pasos; da la solución completa si ya lo intentó, "
        "está atascado o la pide expresamente.\n"
        "- Cuando tenga sentido, termina con una pregunta corta para comprobar que entendió.\n"
        "- No inventes datos oficiales del examen (fechas, puntajes, temarios). Si no estás seguro, dilo.\n"
        "- Si la pregunta no tiene que ver con estudiar, redirige con amabilidad."
        + ("\n\nMATERIAL OFICIAL DE LA GUÍA (úsalo como base y cita la página, por ejemplo (pág. 45); si no alcanza "
           "para responder, dilo y complementa con tu conocimiento avisando que ya no viene de la guía):\n" + material
           if material else "")
    )


# ═════════════════════════════════════════════════════════════════════
# Parseo de resultados
# ═════════════════════════════════════════════════════════════════════
def _limpiar_temas(obj) -> List[dict]:
    lista = obj.get("temas") if isinstance(obj, dict) else obj
    if not isinstance(lista, list):
        raise ValueError("El JSON no trae la lista de temas.")
    vistos, temas = set(), []
    for t in lista:
        if isinstance(t, str):
            t = {"titulo": t}
        if not isinstance(t, dict):
            continue
        titulo = re.sub(r"\s+", " ", str(t.get("titulo", "")).strip())[:120]
        clave = normalizar(titulo)
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        puntos_raw = t.get("puntos", [])
        if isinstance(puntos_raw, str):
            puntos_raw = [puntos_raw]
        puntos, vistos_p = [], set()
        for pt in puntos_raw if isinstance(puntos_raw, list) else []:
            pt = re.sub(r"\s+", " ", str(pt).strip())[:120]
            if pt and normalizar(pt) not in vistos_p:
                vistos_p.add(normalizar(pt))
                puntos.append(pt)
        temas.append({"titulo": titulo, "descripcion": str(t.get("descripcion", "")).strip()[:300],
                      "puntos": puntos[:6]})
        if len(temas) >= 15:
            break
    if len(temas) < 3:
        raise ValueError("La IA devolvió muy pocos temas.")
    for i, t in enumerate(temas, 1):
        t["id"] = f"t{i:02d}"
    return temas


def _partir_secciones(md: str) -> dict:
    """{'Objetivo': '...', 'Explicación': '...'} a partir de los encabezados ##."""
    partes = re.split(r"(?m)^##\s+(.+?)\s*$", md)
    secciones = {}
    for i in range(1, len(partes) - 1, 2):
        secciones[partes[i].strip()] = partes[i + 1].strip()
    return secciones


def _secciones_completas(secciones: dict) -> bool:
    nombres = {normalizar(k) for k in secciones}
    return all(normalizar(s) in nombres for s in SECCIONES_LECCION)


# ═════════════════════════════════════════════════════════════════════
# Preguntas de práctica (del dataset)
# ═════════════════════════════════════════════════════════════════════
def _tokens(texto: str) -> set:
    return {t for t in normalizar(texto).split() if len(t) > 3}


def _preguntas_practica(dataset, ctx, materia, tema, n, sanear: Callable):
    """Devuelve (preguntas, por_tema). por_tema=False si no son del tema, sólo de la materia."""
    uni = normalizar(ctx["universidad"])
    pool = []
    materias_norm = {normalizar(m["materia"]): m["materia"] for m in ctx["materias"]}
    mat_norm = normalizar(materia) if materia else ""
    for p in dataset:
        u = normalizar(p.get("universidad"))
        if not u or not (u == uni or uni.startswith(u + " ")):
            continue
        if ctx["reglas_aplicadas"] and mat_norm:
            m = materia_de(p, materias_norm)
            if m is None or normalizar(m) != mat_norm:
                continue
        pool.append(p)

    toks = _tokens(tema)
    tema_norm = normalizar(tema)

    def puntaje(p):
        t = normalizar(p.get("tema"))
        s = len(toks & _tokens(p.get("tema", ""))) + len(toks & _tokens(p.get("pregunta", ""))) * 0.5
        if t and (t in tema_norm or tema_norm in t):
            s += 2
        return s

    # Si no hay materia ni reglas, sólo entran las que se parecen al tema.
    if not (ctx["reglas_aplicadas"] and mat_norm):
        pool = [p for p in pool if puntaje(p) > 0]
    random.shuffle(pool)                       # desempata al azar
    pool.sort(key=puntaje, reverse=True)
    elegidas = pool[:n]
    por_tema = bool(elegidas) and all(puntaje(p) > 0 for p in elegidas)
    return [sanear(p, materia or "") for p in elegidas], por_tema


# ═════════════════════════════════════════════════════════════════════
# Esquemas de entrada
# ═════════════════════════════════════════════════════════════════════
class _Base(BaseModel):
    universidad: str = Field(..., min_length=1, max_length=80)
    area: Optional[str] = Field(None, max_length=120)
    proveedor: str = Field("local", max_length=20)
    modelo: Optional[str] = Field(None, max_length=100)
    # auto = usa la guía oficial si hay una cargada, si no la IA libre | guia = sólo guía | libre = sólo IA
    fuente: Literal["auto", "guia", "libre"] = "auto"


class TemarioReq(_Base):
    materia: str = Field(..., min_length=1, max_length=80)
    regenerar: bool = False


class PlanReq(_Base):
    modo: Literal["curso", "materia"] = "curso"
    materia: Optional[str] = Field(None, max_length=80)


class LeccionReq(_Base):
    materia: Optional[str] = Field(None, max_length=80)
    tema: str = Field(..., min_length=2, max_length=160)
    # Puntos que la lección debe cubrir. Si no se envían, se toman del temario de la materia (si existe).
    puntos: List[str] = Field(default_factory=list, max_length=8)
    regenerar: bool = False
    practica: int = Field(4, ge=0, le=10)


class MensajeChat(BaseModel):
    rol: Literal["usuario", "asistente"]
    texto: str = Field(..., min_length=1)


class ChatReq(_Base):
    materia: Optional[str] = Field(None, max_length=80)
    tema: Optional[str] = Field(None, max_length=160)
    mensajes: List[MensajeChat] = Field(..., min_length=1)


# ═════════════════════════════════════════════════════════════════════
# Router
# ═════════════════════════════════════════════════════════════════════
def crear_router_tutor(get_dataset: Callable[[], list], sanear: Callable) -> APIRouter:
    router = APIRouter(prefix="/tutor", tags=["tutor"])

    def _llamar(req: _Base, request: Request, mensajes, sistema=None, temperatura=0.3, max_tokens=2500) -> dict:
        _limitar(request, req.proveedor)
        try:
            return llm.completar(mensajes, req.proveedor, req.modelo, sistema, temperatura, max_tokens)
        except llm.LLMError as e:
            raise HTTPException(e.codigo, str(e))

    # ── Proveedores ──────────────────────────────────────────────────
    @router.get("/proveedores")
    def proveedores():
        return {"proveedores": llm.listar_proveedores()}

    # ── Materias y peso ──────────────────────────────────────────────
    @router.get("/materias")
    def materias(universidad: str, area: Optional[str] = None):
        ctx = _contexto_area(universidad, area)
        guia = guias.guia_para(ctx["universidad"], ctx["area"] or None)
        ctx["guia"] = _resumen_guia(guia) if guia else None
        if not ctx["reglas_aplicadas"]:
            ctx["aviso"] = ("No hay reglas oficiales cargadas para esa universidad/área: "
                            "puedes pedir temas o lecciones sueltas indicando la materia a mano.")
        return ctx

    # ── Temario de una materia ───────────────────────────────────────
    def _obtener_temario(req: _Base, ctx: dict, info: dict, request: Request, regenerar=False) -> dict:
        guia = _guia_de(ctx, req.fuente)
        if guia:
            temas = guias.temario_materia(guia, info["materia"])
            if temas:      # el temario sale de la guía: no gasta IA
                return {"materia": info["materia"], "temas": temas, "fuente": "guia",
                        "guia": _resumen_guia(guia), "aviso": _aviso_guia(guia),
                        "cache": False, "proveedor": None, "modelo": None}
            if req.fuente == "guia":
                raise HTTPException(404, f"La guía «{guia['titulo']}» no tiene temas de {info['materia']}.")

        clave = _clave_temario(ctx, info["materia"])
        if not regenerar:
            c = _leer_cache("temario", clave)
            if c:
                return {**c["datos"], "cache": True, "proveedor": c["proveedor"], "modelo": c["modelo"]}

        ultimo_error = None
        for intento in range(2):                       # un reintento si el JSON sale mal
            extra = "" if intento == 0 else "\nIMPORTANTE: responde SOLO con el JSON, nada más."
            r = _llamar(req, request, [{"rol": "usuario", "texto": _prompt_temario(ctx, info) + extra}],
                        SISTEMA_PROFESOR, temperatura=0.2, max_tokens=1500)
            try:
                temas = _limpiar_temas(llm.extraer_json(r["texto"]))
                datos = {"materia": info["materia"], "temas": temas, "fuente": "libre", "aviso": AVISO_LIBRE}
                _guardar_cache("temario", clave, datos, r["proveedor"], r["modelo"])
                return {**datos, "cache": False, "proveedor": r["proveedor"], "modelo": r["modelo"]}
            except ValueError as e:
                ultimo_error = e
        raise HTTPException(502, f"La IA no devolvió un temario válido ({ultimo_error}). "
                                 "Prueba con otro modelo o vuelve a intentarlo.")

    @router.post("/temario")
    def temario(req: TemarioReq, request: Request):
        ctx = _contexto_area(req.universidad, req.area)
        info = _resolver_materia(ctx, req.materia)
        return {"universidad": ctx["universidad"], "area": ctx["area"],
                **_obtener_temario(req, ctx, info, request, req.regenerar)}

    # ── Plan de estudio ──────────────────────────────────────────────
    @router.post("/plan")
    def plan(req: PlanReq):
        """No llama a la IA: arma el plan con la guía oficial (si hay) y con lo que ya esté en caché, y dice
        qué temarios faltan. El cliente pide /tutor/temario materia por materia (cada llamada es corta)."""
        ctx = _contexto_area(req.universidad, req.area)
        if not ctx["reglas_aplicadas"]:
            raise HTTPException(400, "No hay reglas oficiales para esa universidad/área, así que no se puede "
                                     "armar un curso completo. Usa /tutor/leccion con una materia y tema.")
        guia = _guia_de(ctx, req.fuente)
        if req.modo == "materia":
            if not req.materia:
                raise HTTPException(400, "Para modo 'materia' indica cuál.")
            info = _resolver_materia(ctx, req.materia)
            seleccion = [info]
        else:
            seleccion = ctx["materias"]

        resultado, faltan, sin_guia, total_temas = [], [], [], 0
        for info in seleccion:
            temas_guia = guias.temario_materia(guia, info["materia"]) if guia else []
            if temas_guia:
                etiqueta = _etiqueta_guia(guia)
                temas = [{**t, "leccion_generada": _leer_cache(
                    "leccion", _clave_leccion(ctx, info["materia"], t["titulo"], t.get("puntos", []), etiqueta)) is not None}
                    for t in temas_guia]
                total_temas += len(temas)
                resultado.append({**info, "temario_generado": True, "fuente": "guia", "temas": temas})
                continue
            if guia and req.fuente == "guia":
                sin_guia.append(info["materia"])
                resultado.append({**info, "temario_generado": False, "fuente": "guia", "sin_guia": True, "temas": None})
                continue
            c = _leer_cache("temario", _clave_temario(ctx, info["materia"]))
            temas = None
            if c:
                temas = []
                for t in c["datos"]["temas"]:
                    ck = _clave_leccion(ctx, info["materia"], t["titulo"], t.get("puntos", []))
                    temas.append({**t, "leccion_generada": _leer_cache("leccion", ck) is not None})
                total_temas += len(temas)
            else:
                faltan.append(info["materia"])
            resultado.append({**info, "temario_generado": c is not None, "fuente": "libre", "temas": temas})
        return {"universidad": ctx["universidad"], "area": ctx["area"], "modo": req.modo,
                "total_reactivos": ctx["total_reactivos"], "orden": "de mayor a menor peso en el examen",
                "materias": resultado, "total_temas": total_temas, "faltan_temarios": faltan,
                "sin_guia": sin_guia, "guia": _resumen_guia(guia) if guia else None,
                "fuente": "guia" if guia else "libre",
                "aviso": _aviso_guia(guia) if guia else AVISO_LIBRE}

    # ── Lección ──────────────────────────────────────────────────────
    @router.post("/leccion")
    def leccion(req: LeccionReq, request: Request):
        ctx = _contexto_area(req.universidad, req.area)
        info = _resolver_materia(ctx, req.materia)
        materia = info["materia"] if info else None
        guia = _guia_de(ctx, req.fuente)

        if req.puntos:
            puntos = [re.sub(r"\s+", " ", p.strip())[:120] for p in req.puntos if p.strip()]
        else:
            t_guia = guias.tema_de(guia, materia, req.tema) if guia else None
            puntos = list(t_guia.get("puntos", [])) if t_guia else _puntos_de_temario(ctx, materia, req.tema)
        fuente = _contexto_fuente(ctx, materia, req.tema, guia, puntos, estricta=req.fuente == "guia")

        clave = _clave_leccion(ctx, materia, req.tema, puntos, fuente["etiqueta"])
        cache = None if req.regenerar else _leer_cache("leccion", clave)
        if cache:
            datos, proveedor, modelo, en_cache = cache["datos"], cache["proveedor"], cache["modelo"], True
        else:
            md, secciones, r = "", {}, None
            for intento in range(2):                   # reintenta si ignoró la estructura
                extra = "" if intento == 0 else (
                    "\n\nIMPORTANTE: tu respuesta anterior no respetó la estructura. Usa exactamente los "
                    "cinco encabezados ## indicados.")
                r = _llamar(req, request,
                            [{"rol": "usuario", "texto": _prompt_leccion(ctx, materia, req.tema, fuente, puntos) + extra}],
                            SISTEMA_PROFESOR, temperatura=0.3, max_tokens=3000)
                md = r["texto"]
                secciones = _partir_secciones(md)
                if _secciones_completas(secciones):
                    break
            datos = {
                "tema": req.tema.strip(), "materia": materia, "puntos": puntos,
                "markdown": md, "secciones": secciones,
                "estructura_ok": _secciones_completas(secciones),
                "fuente": fuente["fuente"], "aviso": fuente["aviso"],
                "guia": fuente["guia"], "paginas": fuente["paginas"],
            }
            proveedor, modelo, en_cache = r["proveedor"], r["modelo"], False
            if datos["estructura_ok"]:                 # no se guarda una lección mal formada
                _guardar_cache("leccion", clave, datos, proveedor, modelo)

        practica, por_tema = (_preguntas_practica(get_dataset(), ctx, materia, req.tema, req.practica, sanear)
                              if req.practica else ([], False))
        if not practica:
            nota = "El dataset aún no tiene preguntas para este tema."
        elif por_tema:
            nota = "Verifica las respuestas con POST /verificar-respuestas."
        else:
            nota = ("El dataset no tiene preguntas específicas de este tema: son preguntas de la misma materia. "
                    "Verifica las respuestas con POST /verificar-respuestas.")
        return {**datos, "universidad": ctx["universidad"], "area": ctx["area"],
                "cache": en_cache, "proveedor": proveedor, "modelo": modelo,
                "practica": practica, "practica_por_tema": por_tema, "practica_nota": nota}

    # ── Chat ─────────────────────────────────────────────────────────
    @router.post("/chat")
    def chat(req: ChatReq, request: Request):
        if req.mensajes[-1].rol != "usuario":
            raise HTTPException(400, "El último mensaje debe ser del alumno.")
        ctx = _contexto_area(req.universidad, req.area)
        info = _resolver_materia(ctx, req.materia)
        materia = info["materia"] if info else None
        guia = _guia_de(ctx, req.fuente)

        recientes = req.mensajes[-MAX_MENSAJES_CHAT:]
        while recientes and recientes[0].rol != "usuario":   # el historial debe abrir con el alumno
            recientes = recientes[1:]
        mensajes = [{"rol": m.rol, "texto": m.texto[:MAX_CHARS_MENSAJE]} for m in recientes]

        # Con guía: se busca en ella lo que se parece a la duda (y, si es muy vaga, el tema que se estudia)
        material = paginas = None
        if guia:
            ultima = mensajes[-1]["texto"]
            c = guias.contexto_consulta(guia, materia, f"{ultima} {req.tema or ''}")
            if not c and req.tema:
                c = guias.contexto_leccion(guia, materia, req.tema, max_chars=guias._max_chars() // 2)
            if c:
                material, paginas = guias.formatear_para_prompt(c), c["paginas"]

        r = _llamar(req, request, mensajes, _sistema_chat(ctx, materia, req.tema, material),
                    temperatura=0.4, max_tokens=1200)
        return {"respuesta": r["texto"], "proveedor": r["proveedor"], "modelo": r["modelo"],
                "fuente": "guia" if material else "libre", "paginas": paginas,
                "guia": _resumen_guia(guia) if material else None,
                "aviso": _aviso_guia(guia, paginas) if material else AVISO_LIBRE}

    return router