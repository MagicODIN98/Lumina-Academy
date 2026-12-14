# backend/reglas_examen.py
# ─────────────────────────────────────────────────────────────────────
# Arma exámenes siguiendo la distribución oficial por universidad/área
# definida en modeloIA/configuraciones/reglas_universidades.json
# (ej. UNAM Área 1 = 120 reactivos: 26 Matemáticas, 16 Física, ...).
#
# Sin dependencias externas. El módulo no toca el dataset en disco:
# recibe la lista de preguntas ya cargada.
# ─────────────────────────────────────────────────────────────────────

import json
import os
import random
import re
import unicodedata
from collections import defaultdict
from typing import Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGLAS_PATH = os.path.join(
    PROJECT_ROOT, "modeloIA", "configuraciones", "reglas_universidades.json"
)


def _norm(texto) -> str:
    """minúsculas, sin acentos, sin signos: 'Físico-Matemáticas' -> 'fisico matematicas'."""
    s = unicodedata.normalize("NFD", str(texto or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9]+", " ", s.lower())
    return s.strip()


normalizar = _norm   # alias público (lo usa el tutor)


# ── Carga de reglas ──────────────────────────────────────────────────
def cargar_reglas(ruta: str = REGLAS_PATH) -> dict:
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"⚠️  No se pudieron cargar las reglas ({ruta}): {e}")
        return {}


REGLAS: dict = cargar_reglas()


# ── Resolver universidad / área hacia las llaves del JSON ────────────
# El frontend manda CÓDIGOS de área (FM, BCS, ICFM...). Cada código apunta
# a un fragmento del nombre de la llave en el JSON, así no se rompe si
# cambias el prefijo ("Area 1: ...").
CODIGOS_AREA = {
    ("unam", "FM"): "fisico matematicas",
    ("unam", "BCS"): "biologicas quimicas",
    ("ipn", "ICFM"): "fisico matematicas",
}


def resolver_universidad(universidad: str, reglas: dict = None) -> Optional[str]:
    reglas = REGLAS if reglas is None else reglas
    u = _norm(universidad)
    if not u:
        return None
    for key in reglas:
        k = _norm(key)
        if k == u or k.startswith(u + " "):
            return key
    return None


def resolver_area(uni_key: str, area: Optional[str], reglas: dict = None) -> Optional[str]:
    """Devuelve la llave de área del JSON, o None si no hay reglas para esa área."""
    reglas = REGLAS if reglas is None else reglas
    areas = reglas.get(uni_key, {})
    if not areas:
        return None

    # Reglas marcadas "(General)" aplican a cualquier área de esa universidad.
    generales = [k for k in areas if "general" in _norm(k).split()]

    a = _norm(area)
    if a:
        # 1) código del frontend
        fragmento = CODIGOS_AREA.get((_norm(uni_key), str(area).strip().upper()))
        if fragmento:
            for key in areas:
                if fragmento in _norm(key):
                    return key
        # 2) nombre completo (exacto o contenido en la llave, o al revés)
        for key in areas:
            k = _norm(key)
            if a == k or a in k or k in a:
                return key

    if generales:
        return generales[0]
    return None


# ── Materia de cada pregunta ─────────────────────────────────────────
# El dataset aún no tiene el campo `materia`; usamos `materia` si existe y,
# si no, `tema`/`area` + esta tabla de equivalencias. Cada valor es la lista
# de nombres de materia aceptables (en orden de preferencia): se elige el
# primero que exista en las reglas del área.
_MAT = ("matematicas", "pensamiento matematico")
_ESP = ("espanol",)
_ALIAS_RAW = {
    _MAT: ["algebra", "funciones", "geometria", "trigonometria", "calculo",
           "aritmetica", "probabilidad", "estadistica"],
    ("fisica",): ["trabajo y energia", "movimiento armonico", "cinematica", "dinamica"],
    ("quimica",): [],
    ("biologia",): ["genetica y biologia celular", "estructuras celulares", "ecologia"],
    _ESP: ["lenguaje", "analisis de texto", "ortografia", "sinonimos", "antonimos",
           "analogias", "paráfrasis", "parafrasis", "tipos de textos", "tipos de fichas",
           "ficha de comentarios", "funcion apelativa", "funcion de la lengua",
           "narracion correcta", "narracion breve", "descripcion", "oraciones principales",
           "analisis de oraciones", "redaccion correcta", "redaccion y ortografia"],
    ("literatura",): ["poesia", "tragedia", "narrativa", "poetica de aristoteles",
                      "personajes", "caracteristicas del realismo", "corrientes literarias",
                      "literatura realista"],
    ("historia de mexico",): ["independencia", "revolucion de ayutla", "porfiriato",
                              "revolucion mexicana", "mexico post revolucion",
                              "estado mexicano", "gobierno de adolfo lopez mateos"],
    ("historia universal",): ["guerra fria", "globalizacion", "imperialismo",
                              "caida del bloque socialista", "crisis economica de 1929"],
    ("geografia",): [],
}
ALIAS_MATERIA: dict = {}
for _targets, _temas in _ALIAS_RAW.items():
    ALIAS_MATERIA[_targets[0]] = _targets          # 'fisica' -> ('fisica',)
    if _targets is _MAT:
        ALIAS_MATERIA["matematicas"] = _MAT
    for _t in _temas:
        ALIAS_MATERIA[_norm(_t)] = _targets


def materia_de(pregunta: dict, materias_norm: dict) -> Optional[str]:
    """
    materias_norm: {nombre_normalizado: nombre_canónico} de las reglas del área.
    Devuelve el nombre canónico de la materia, o None si no se puede asignar.
    """
    for campo in ("materia", "tema", "area"):
        valor = _norm(pregunta.get(campo))
        if not valor or valor in ("none", "nan", "general"):
            continue
        if valor in materias_norm:                       # coincide exacto
            return materias_norm[valor]
        for objetivo in ALIAS_MATERIA.get(valor, ()):    # coincide por alias
            if objetivo in materias_norm:
                return materias_norm[objetivo]
    return None


# ── Distribución ─────────────────────────────────────────────────────
def distribucion_oficial(reglas_area: dict) -> dict:
    """{materia: cantidad} en el orden del JSON."""
    return {
        m: int(info.get("cantidad", 0))
        for m, info in reglas_area.get("materias", {}).items()
        if isinstance(info, dict)
    }


def escalar_distribucion(dist: dict, total: int) -> dict:
    """Reparte `total` preguntas proporcionalmente (método del mayor resto)."""
    base = sum(dist.values())
    if base <= 0 or total <= 0:
        return {m: 0 for m in dist}
    if total == base:
        return dict(dist)
    cuotas = {m: c * total / base for m, c in dist.items()}
    reparto = {m: int(q) for m, q in cuotas.items()}
    faltan = total - sum(reparto.values())
    por_resto = sorted(dist, key=lambda m: cuotas[m] - reparto[m], reverse=True)
    for m in por_resto[:faltan]:
        reparto[m] += 1
    return reparto


# ── Generador principal ──────────────────────────────────────────────
def generar_con_reglas(
    dataset: list,
    universidad: str,
    area: Optional[str],
    total: Optional[int] = None,
    rango_dificultad: Optional[tuple] = None,
    reglas: dict = None,
    rng: random.Random = None,
) -> Optional[dict]:
    """
    Devuelve None si no hay reglas para (universidad, área): el llamador decide
    qué hacer. Si las hay, devuelve:
      {"preguntas": [(materia, pregunta), ...],
       "meta": {...distribución pedida vs entregada, faltantes...}}

    total=None  -> examen oficial completo (simulacro)
    total=N     -> N preguntas con la misma proporción por materia
    """
    reglas = REGLAS if reglas is None else reglas
    rng = rng or random

    uni_key = resolver_universidad(universidad, reglas)
    area_key = resolver_area(uni_key, area, reglas) if uni_key else None
    if not (uni_key and area_key):
        return None

    reglas_area = reglas[uni_key][area_key]
    oficial = distribucion_oficial(reglas_area)
    total_oficial = sum(oficial.values())
    pedido = oficial if total is None else escalar_distribucion(oficial, total)

    materias_norm = {_norm(m): m for m in oficial}

    # Pool por materia: preguntas de la universidad, sin importar la etiqueta de
    # área (una pregunta de Biología sirve en cualquier examen que pida Biología).
    uni_norm = _norm(uni_key)
    pools = defaultdict(list)
    sin_materia = 0
    for p in dataset:
        u = _norm(p.get("universidad"))
        if not (u == uni_norm or uni_norm.startswith(u + " ") and u):
            continue
        m = materia_de(p, materias_norm)
        if m is None:
            sin_materia += 1
            continue
        pools[m].append(p)

    def en_rango(p):
        if not rango_dificultad:
            return True
        try:
            return rango_dificultad[0] <= float(p.get("dificultad", 0.5)) <= rango_dificultad[1]
        except (TypeError, ValueError):
            return True

    preguntas, detalle, nivel_relajado = [], [], []
    for materia, cantidad in pedido.items():
        if cantidad <= 0:
            continue
        pool = pools.get(materia, [])
        preferidas = [p for p in pool if en_rango(p)]
        elegidas = rng.sample(preferidas, min(cantidad, len(preferidas)))
        # Si el filtro de dificultad deja corta la materia, se completa con
        # otras de la MISMA materia: la distribución pesa más que el nivel.
        if len(elegidas) < cantidad:
            ids = {id(p) for p in elegidas}
            resto = [p for p in pool if id(p) not in ids]
            extra = rng.sample(resto, min(cantidad - len(elegidas), len(resto)))
            if extra:
                nivel_relajado.append(materia)
            elegidas += extra
        rng.shuffle(elegidas)
        preguntas.extend((materia, p) for p in elegidas)
        detalle.append({
            "materia": materia,
            "pedido": cantidad,
            "entregado": len(elegidas),
            "faltan": cantidad - len(elegidas),
            "disponibles_en_dataset": len(pool),
        })

    entregado = len(preguntas)
    return {
        "preguntas": preguntas,
        "meta": {
            "universidad": uni_key,
            "area": area_key,
            "total_oficial": total_oficial,
            "total_pedido": sum(pedido.values()),
            "total_entregado": entregado,
            "completo": entregado == sum(pedido.values()),
            "distribucion": detalle,
            "nivel_relajado": nivel_relajado,
            "preguntas_sin_materia_en_dataset": sin_materia,
        },
    }