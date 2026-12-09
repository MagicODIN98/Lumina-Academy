"""Normaliza las etiquetas `universidad`, `area` y `tema` de dataset.json.

Uso (desde cualquier carpeta):
    python modeloIA/red_neuronal/limpiar_dataset.py             # solo muestra el reporte
    python modeloIA/red_neuronal/limpiar_dataset.py --aplicar   # guarda (crea un .bak)

Qué hace:
  - Une variantes de una misma etiqueta (mayúsculas, acentos, espacios).
  - area: un número ("2") se convierte en el área con ese número de
    reglas_universidades.json para esa universidad; si no existe, queda en null.
    Los valores vacíos / "nan" / basura también quedan en null (nunca "nan").
  - tema: valores vacíos o basura ("2", "TEMAS") pasan a "General".
  - No inventa nada: lo que no se puede resolver se deja en null y se reporta.
"""

import argparse
import collections
import json
import math
import os
import re
import shutil
import time
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_DATASET = os.path.join(AQUI, "..", "dataset", "dataset.json")
RUTA_REGLAS = os.path.join(AQUI, "..", "configuraciones", "reglas_universidades.json")

VACIOS = {"", "nan", "none", "null"}
TEMA_BASURA = {"temas"}                 # valores que no son un tema real
TEMA_CORRECCIONES = {"algebra": "Álgebra"}   # clave sin acentos -> forma correcta


def clave(valor):
    """Clave de comparación: sin acentos, minúsculas y espacios colapsados."""
    s = unicodedata.normalize("NFKD", str(valor).strip().lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s)


def es_vacio(valor):
    if valor is None:
        return True
    if isinstance(valor, float) and math.isnan(valor):
        return True
    return clave(valor) in VACIOS


def mayuscula_inicial(texto):
    return texto[:1].upper() + texto[1:]


def elegir_canonica(variantes, preferidas=()):
    """De varias formas de escribir lo mismo, elige la mejor.

    Prioridad: coincide con reglas_universidades.json > lleva acentos >
    no está TODO EN MAYÚSCULAS > es la más frecuente.
    """
    def puntaje(item):
        texto, cuenta = item
        return (
            texto in preferidas,
            any(ord(c) > 127 for c in texto),
            not (texto.isupper() and len(texto) > 1),
            cuenta,
        )
    mejor = max(variantes.items(), key=puntaje)[0]
    return mayuscula_inicial(mejor)


def construir_mapa(valores, preferidas=()):
    """{valor original -> valor canónico} para todos los valores no vacíos."""
    grupos = collections.defaultdict(collections.Counter)
    for v in valores:
        if not es_vacio(v):
            grupos[clave(v)][str(v).strip()] += 1
    mapa = {}
    for k, variantes in grupos.items():
        canonica = elegir_canonica(variantes, preferidas)
        for original in variantes:
            mapa[original] = canonica
    return mapa


def cargar_reglas(ruta):
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def limpiar(datos, reglas):
    """Devuelve (datos_limpios, cambios) sin modificar `datos`."""
    unis_reglas = list(reglas.keys())
    areas_reglas = [a for u in reglas.values() for a in u.keys()]
    # número de área por universidad, sacado de los nombres ("Area 2: ...")
    numero_a_area = {
        u: {m.group(1): a for a in areas if (m := re.match(r"^[AÁaá]rea\s*(\d+)", a))}
        for u, areas in reglas.items()
    }

    mapa_uni = construir_mapa([p.get("universidad") for p in datos], unis_reglas)
    mapa_area = construir_mapa(
        [p.get("area") for p in datos if not str(p.get("area", "")).strip().isdigit()],
        areas_reglas,
    )
    mapa_tema = construir_mapa(
        [p.get("tema") for p in datos if not str(p.get("tema", "")).strip().isdigit()],
    )

    limpios, cambios = [], collections.defaultdict(collections.Counter)
    for p in datos:
        q = dict(p)

        uni = p.get("universidad")
        q["universidad"] = None if es_vacio(uni) else mapa_uni[str(uni).strip()]

        area = p.get("area")
        if es_vacio(area):
            q["area"] = None
        elif str(area).strip().isdigit():
            q["area"] = numero_a_area.get(q["universidad"], {}).get(str(area).strip())
        else:
            q["area"] = mapa_area[str(area).strip()]

        tema = p.get("tema")
        if es_vacio(tema) or str(tema).strip().isdigit() or clave(tema) in TEMA_BASURA:
            q["tema"] = "General"
        else:
            q["tema"] = TEMA_CORRECCIONES.get(clave(tema), mapa_tema[str(tema).strip()])

        for campo in ("universidad", "area", "tema"):
            if p.get(campo) != q[campo] and not (es_vacio(p.get(campo)) and q[campo] is None):
                cambios[campo][(p.get(campo), q[campo])] += 1
        limpios.append(q)
    return limpios, cambios


def mostrar_reporte(datos, limpios, cambios, reglas):
    for campo in ("universidad", "area", "tema"):
        print(f"\n== {campo}: {sum(cambios[campo].values())} filas cambian ==")
        for (antes, despues), n in sorted(cambios[campo].items(), key=lambda kv: -kv[1]):
            print(f"  {n:>3} × {antes!r} -> {despues!r}")

    print("\n== Revisar a mano ==")
    unis = {p["universidad"] for p in limpios if p["universidad"]}
    fuera = sorted(unis - set(reglas))
    if fuera:
        print(f"  Universidades que no están en reglas_universidades.json: {fuera}")
    sin_area = sum(1 for p in limpios if p["area"] is None)
    print(f"  Preguntas sin área (null): {sin_area} de {len(limpios)}")
    areas_reglas = {a for u in reglas.values() for a in u}
    cuenta = collections.Counter(p["area"] for p in limpios if p["area"])
    raras = {a: n for a, n in cuenta.items() if a not in areas_reglas}
    if raras:
        print("  Áreas que no están en reglas_universidades.json "
              "(¿son materias o áreas sin definir?):")
        for a, n in sorted(raras.items(), key=lambda kv: -kv[1]):
            print(f"    {n:>3} × {a}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--aplicar", action="store_true", help="guardar los cambios (crea un .bak)")
    ap.add_argument("--ruta", default=RUTA_DATASET, help="dataset.json a limpiar")
    args = ap.parse_args()

    with open(args.ruta, "r", encoding="utf-8") as f:
        datos = json.load(f)
    reglas = cargar_reglas(RUTA_REGLAS)

    limpios, cambios = limpiar(datos, reglas)
    mostrar_reporte(datos, limpios, cambios, reglas)

    if not args.aplicar:
        print("\n(Solo reporte. Usa --aplicar para guardar.)")
        return
    if limpios == datos:
        print("\nNada que cambiar.")
        return

    respaldo = f"{args.ruta}.{time.strftime('%Y%m%d-%H%M%S')}.bak"
    shutil.copy2(args.ruta, respaldo)
    tmp = args.ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(limpios, f, indent=2, ensure_ascii=False)
    os.replace(tmp, args.ruta)
    print(f"\nGuardado. Respaldo en {respaldo}")


if __name__ == "__main__":
    main()