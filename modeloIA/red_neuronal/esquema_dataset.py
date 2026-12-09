"""Esquema v2 de dataset.json: utilidades, validador y migración.

Uso (desde cualquier carpeta):
    python modeloIA/red_neuronal/esquema_dataset.py             # solo reporte
    python modeloIA/red_neuronal/esquema_dataset.py --aplicar   # migra a v2 (crea un .bak)

El esquema v2 es ADITIVO: no cambia `opciones`, `respuesta` ni `id`, así que la API, el
generador y el frontend siguen funcionando igual. Añade:
    esquema   : 2
    imagenes  : [{"ruta": "modeloIA/dataset/assets/fig_ab12.png", "rol": "enunciado"}]
                (rol: enunciado | opciones | compartida). `imagen_path` replica la primera.
    fuente    : {"archivo": ..., "pagina": ..., "numero": ...} o null (de dónde salió)
    creado    : fecha ISO de cuando se guardó (null en las preguntas antiguas)

Única corrección de datos: las rutas antiguas de imagen como "dataset/assets/x.jpg" (relativas
a modeloIA/) pasan a "modeloIA/dataset/assets/x.jpg" (relativas a la raíz del proyecto, que es
como las leen la API, el generador y el exportador), solo si el archivo existe ahí.
"""
import argparse
import collections
import datetime
import json
import os
import re
import shutil
import time
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
RUTA_DATASET = os.path.join(RAIZ, "modeloIA", "dataset", "dataset.json")

ESQUEMA_VERSION = 2
ROLES = ("enunciado", "opciones", "compartida")
LETRAS = "ABCDEFGH"


def parsear_opciones(opciones):
    """Lista de opciones a partir de una lista o de un texto 'A) x ; B) y ; ...'."""
    if isinstance(opciones, str):
        opciones = opciones.split(";")
    return [str(o).strip() for o in (opciones or []) if str(o).strip()]


def _ruta_desde_raiz(ruta, raiz):
    """'dataset/assets/x.jpg' (relativa a modeloIA/) -> 'modeloIA/dataset/assets/x.jpg'."""
    if ruta and not os.path.exists(os.path.join(raiz, ruta)) \
            and os.path.exists(os.path.join(raiz, "modeloIA", ruta)):
        return f"modeloIA/{ruta}"
    return ruta


def migrar_pregunta(p, raiz=RAIZ):
    """Devuelve una copia en esquema v2 (añade campos; solo corrige rutas de imagen antiguas)."""
    q = dict(p)
    if q.get("imagen_path"):
        q["imagen_path"] = _ruta_desde_raiz(q["imagen_path"], raiz)
    if not isinstance(q.get("imagenes"), list):
        ruta = q.get("imagen_path")
        q["imagenes"] = [{"ruta": ruta, "rol": "enunciado"}] if ruta else []
    else:
        q["imagenes"] = [{**i, "ruta": _ruta_desde_raiz(i.get("ruta"), raiz)} for i in q["imagenes"]]
    if q["imagenes"] and not q.get("imagen_path"):
        q["imagen_path"] = q["imagenes"][0]["ruta"]
    q.setdefault("fuente", None)
    q.setdefault("creado", None)
    q["esquema"] = ESQUEMA_VERSION
    return q


def preparar_para_guardar(p):
    """Migra a v2, fija la fecha de creación y quita las claves temporales (_algo)."""
    q = migrar_pregunta(p)
    if not q.get("creado"):
        q["creado"] = datetime.date.today().isoformat()
    return {k: v for k, v in q.items() if not k.startswith("_")}


def validar_pregunta(p, raiz=RAIZ):
    """Lista de problemas de una pregunta (vacía si está bien)."""
    problemas = []
    if not str(p.get("pregunta") or "").strip():
        problemas.append("pregunta vacía")

    ops = parsear_opciones(p.get("opciones"))
    if len(ops) != 4:
        problemas.append(f"tiene {len(ops)} opciones (se esperan 4)")
    if len(ops) == 1 and re.fullmatch(r"[A-Da-d](\s*,\s*[A-Da-d])+", ops[0]):
        problemas.append("opciones de relleno (A,B,C,D)")

    resp = str(p.get("respuesta") or "").strip().upper()
    if resp not in list(LETRAS[:len(ops)]):
        problemas.append(f"respuesta '{resp}' fuera de rango")

    imagenes = p.get("imagenes")
    if not imagenes and p.get("imagen_path"):
        imagenes = [{"ruta": p["imagen_path"], "rol": "enunciado"}]
    for img in imagenes or []:
        ruta = img.get("ruta")
        if not ruta or not os.path.exists(os.path.join(raiz, ruta)):
            problemas.append(f"imagen no encontrada: {ruta}")
        if img.get("rol") not in ROLES:
            problemas.append(f"rol de imagen desconocido: {img.get('rol')!r}")
    return problemas


def _clave_texto(texto):
    s = unicodedata.normalize("NFKD", str(texto).lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--aplicar", action="store_true", help="migrar a esquema v2 (crea un .bak)")
    ap.add_argument("--ruta", default=RUTA_DATASET, help="dataset.json a revisar")
    args = ap.parse_args()

    with open(args.ruta, "r", encoding="utf-8") as f:
        datos = json.load(f)

    versiones = collections.Counter(p.get("esquema", 1) for p in datos)
    print(f"{len(datos)} preguntas | esquema: {dict(sorted(versiones.items()))}")

    por_tipo = collections.Counter()
    con_problemas = []
    for i, p in enumerate(datos):
        probs = validar_pregunta(p)
        for m in probs:
            por_tipo[re.sub(r"\d+|'[^']*'", "N", m)] += 1
        if probs:
            con_problemas.append((i, p, probs))
    print(f"\n== {len(con_problemas)} preguntas con problemas ==")
    for tipo, n in por_tipo.most_common():
        print(f"  {n:>3} × {tipo}")
    for i, p, probs in con_problemas[:15]:
        print(f"  #{i}: {str(p.get('pregunta'))[:55]!r} -> {'; '.join(probs)}")
    if len(con_problemas) > 15:
        print(f"  ... y {len(con_problemas) - 15} más")

    grupos = collections.defaultdict(list)
    for i, p in enumerate(datos):
        grupos[_clave_texto(p.get("pregunta"))].append(i)
    duplicadas = [idx for idx in grupos.values() if len(idx) > 1]
    if duplicadas:
        print(f"\n== {len(duplicadas)} textos de pregunta repetidos ==")
        for idx in duplicadas[:10]:
            print(f"  filas {idx}")

    if not args.aplicar:
        print("\n(Solo reporte. Usa --aplicar para migrar a esquema v2.)")
        return

    migrados = [migrar_pregunta(p) for p in datos]
    if migrados == datos:
        print("\nNada que migrar.")
        return
    respaldo = f"{args.ruta}.{time.strftime('%Y%m%d-%H%M%S')}.bak"
    shutil.copy2(args.ruta, respaldo)
    tmp = args.ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(migrados, f, indent=2, ensure_ascii=False)
    os.replace(tmp, args.ruta)
    print(f"\nMigrado a esquema v2. Respaldo en {respaldo}")
    print("No se borró ni corrigió ninguna pregunta (salvo rutas de imagen antiguas): los problemas de arriba siguen ahí para que los revises.")


if __name__ == "__main__":
    main()