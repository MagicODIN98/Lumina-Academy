"""Progreso guardado de la extracción de documentos.

Cada respuesta útil de la IA, y la lectura del PDF página por página, se guardan en disco apenas
están listas. Si la carga se interrumpe
(timeout, límite de uso, clave rechazada, cierre del programa), al volver a cargar el MISMO
documento lo ya analizado se reutiliza sin llamar otra vez a la IA ni volver a leer las páginas, y
solo se procesa lo pendiente.

Cómo funciona:
  - Hay un archivo por documento: modeloIA/dataset/progreso/<hash del contenido>.json.
  - Cada respuesta se guarda con la huella de la consulta: el prompt completo (texto de la parte,
    instrucciones, reglas de reglas_universidades.json y tema por defecto) más las imágenes.
    Si algo de eso cambia, esa parte se vuelve a analizar. La universidad y el área que escribes
    en el formulario no van en el prompt (se aplican después), así que cambiarlas no obliga a repetir.
  - No depende del proveedor: lo que analizó Groq se reutiliza si sigues con Gemini.
  - Solo se guardan respuestas que se pudieron interpretar completas.
  - Para empezar de cero, borra la carpeta modeloIA/dataset/progreso (o el archivo del documento).
"""
import hashlib
import json
import os
import time

DIR_PROGRESO = "modeloIA/dataset/progreso"
DIAS_VIGENCIA = 30


def hash_archivo(ruta):
    h = hashlib.sha1()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def clave_respuesta(prompt, imagenes_b64=()):
    """Huella de una consulta a la IA: el prompt y las imágenes que se enviaron."""
    h = hashlib.sha1(prompt.encode("utf-8"))
    for img in imagenes_b64:
        h.update(hashlib.sha1(img.encode("ascii", "ignore")).digest())
    return h.hexdigest()


class Progreso:
    def __init__(self, ruta_documento, directorio=DIR_PROGRESO):
        self.hash = hash_archivo(ruta_documento)
        self.ruta = os.path.join(directorio, self.hash[:16] + ".json")
        self.datos = {"version": 1, "archivo": os.path.basename(ruta_documento), "respuestas": {}}
        try:
            with open(self.ruta, "r", encoding="utf-8") as f:
                cargado = json.load(f)
            if isinstance(cargado.get("respuestas"), dict):
                self.datos["respuestas"] = cargado["respuestas"]
            if isinstance(cargado.get("lectura"), dict):
                self.datos["lectura"] = cargado["lectura"]
        except (OSError, ValueError, AttributeError):
            pass        # no existe o está dañado: se empieza de cero

    def __len__(self):
        return len(self.datos["respuestas"])

    def obtener(self, clave):
        return self.datos["respuestas"].get(clave)

    def guardar(self, clave, texto):
        self.datos["respuestas"][clave] = texto
        self._escribir()

    def tiene_lectura(self):
        return "lectura" in self.datos

    def lectura(self, version, minimo):
        """(texto, paginas_imagen, total) guardados, o None si no hay o ya no valen."""
        l = self.datos.get("lectura")
        if isinstance(l, dict) and l.get("version") == version and l.get("minimo") == minimo:
            try:
                return l["texto"], list(l["paginas_imagen"]), int(l["total"])
            except (KeyError, TypeError, ValueError):
                pass
        return None

    def guardar_lectura(self, version, minimo, texto, paginas_imagen, total):
        self.datos["lectura"] = {"version": version, "minimo": minimo, "texto": texto,
                                 "paginas_imagen": list(paginas_imagen), "total": total}
        self._escribir()

    def _escribir(self):
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        tmp = self.ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, ensure_ascii=False)
        os.replace(tmp, self.ruta)          # escritura atómica: nunca queda un archivo a medias

    def borrar(self):
        self.datos["respuestas"] = {}
        self.datos.pop("lectura", None)
        try:
            os.remove(self.ruta)
        except OSError:
            pass


def limpiar_antiguos(directorio=DIR_PROGRESO, dias=DIAS_VIGENCIA):
    """Borra el progreso de documentos que no se tocan desde hace `dias` días."""
    limite = time.time() - dias * 86400
    try:
        nombres = os.listdir(directorio)
    except OSError:
        return 0
    borrados = 0
    for nombre in nombres:
        ruta = os.path.join(directorio, nombre)
        try:
            if nombre.endswith((".json", ".tmp")) and os.path.getmtime(ruta) < limite:
                os.remove(ruta)
                borrados += 1
        except OSError:
            pass
    return borrados