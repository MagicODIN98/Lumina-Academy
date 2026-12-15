"""Errores de las APIs de IA: qué hacer con cada código HTTP y cómo explicarlo.

- 401 / 403 / 404 (clave mala o filtrada, modelo retirado) no se arreglan reintentando:
  se aborta de inmediato con un mensaje claro, en vez de fallar parte por parte.
- 429 / 5xx (límite de uso, servidor ocupado) se reintentan con espera creciente.
- Si fallan varias partes seguidas se detiene la extracción y se conserva lo ya extraído.
"""
import time

FATALES = {401, 403, 404}
REINTENTABLES = {429, 500, 502, 503, 504}
ESPERAS = (5, 15, 45)          # segundos antes de cada reintento


class ErrorHTTP(Exception):
    def __init__(self, codigo, mensaje):
        super().__init__(f"Error HTTP {codigo}: {mensaje}")
        self.codigo = codigo
        self.mensaje = mensaje


class ErrorConexion(Exception):
    """No hubo respuesta (tiempo agotado, red caída): se reintenta."""


class ExtraccionFallida(Exception):
    """Una parte del documento no dio ninguna pregunta por errores de la IA (no es un fallo del programa)."""


def es_fatal(error):
    return isinstance(error, ErrorHTTP) and error.codigo in FATALES


def con_reintentos(funcion, esperas=ESPERAS, dormir=None, avisar=None):
    """Ejecuta `funcion`; si falla con un error reintentable espera y lo vuelve a intentar."""
    for intento in range(len(esperas) + 1):
        try:
            return funcion()
        except (ErrorHTTP, ErrorConexion) as e:
            reintentable = isinstance(e, ErrorConexion) or e.codigo in REINTENTABLES
            if not reintentable or intento == len(esperas):
                raise
            if avisar:
                motivo = "sin respuesta" if isinstance(e, ErrorConexion) else f"HTTP {e.codigo}"
                avisar(f"{motivo}: reintentando en {esperas[intento]} s "
                       f"({intento + 1}/{len(esperas)})...")
            (dormir or time.sleep)(esperas[intento])


def explicar_error(error, proveedor, key_url="", modelo="", modelo_env=""):
    """Mensaje en español para un error fatal (401/403/404)."""
    if error.codigo == 404:
        donde = (f"Pon uno vigente en la variable de entorno {modelo_env} y vuelve a abrir el programa."
                 if modelo_env else "Revisa el nombre del modelo.")
        return (f"{proveedor}: el modelo «{modelo}» no existe o ya no está disponible "
                f"(HTTP 404): {error.mensaje}\n\n{donde}")
    return (f"{proveedor} rechazó la clave de API (HTTP {error.codigo}): {error.mensaje}\n\n"
            f"Crea una clave nueva en {key_url} y pégala en el campo «API Key». "
            "No la subas a GitHub ni la pegues en capturas o chats.")


def explicar_tamano(error, proveedor):
    """Mensaje para un 413: la petición no cabe en el límite de tokens por minuto del plan."""
    return (f"{proveedor} rechazó la petición por su tamaño (HTTP 413): {error.mensaje}\n\n"
            "Es el límite de tokens por minuto de tu plan: no cabe ni una sola página con las "
            "instrucciones. Opciones:\n"
            "• Usa Gemini para los PDF escaneados.\n"
            "• Baja la resolución de las páginas con la variable de entorno IA_ESCALA_PAGINA "
            "(por ejemplo 1.4).\n"
            "• Sube de plan en la consola del proveedor.")


class Fallos:
    """Cuenta las partes que fallaron y decide cuándo dejar de insistir."""

    def __init__(self, maximo_seguidos=3):
        self.lista = []
        self.detalles = []         # (etiqueta, mensaje completo) de cada fallo
        self.ok = 0                # partes analizadas bien (con o sin preguntas)
        self.fallidas = 0          # partes que fallaron
        self.seguidos = 0
        self.maximo = maximo_seguidos
        self.detenido = False

    def exito(self):
        self.seguidos = 0
        self.ok += 1

    def registrar(self, etiqueta, error):
        """Anota un fallo. Devuelve True si ya hay que detener la extracción."""
        mensaje = str(error)[:500]        # completo: trae las cifras del límite ("Limit X, Requested Y")
        self.lista.append(f"{etiqueta}: {mensaje}")
        self.detalles.append((etiqueta, mensaje))
        self.fallidas += 1
        self.seguidos += 1
        if self.seguidos >= self.maximo:
            self.detenido = True
            self.lista.append(f"Se detuvo tras {self.maximo} fallos seguidos; las partes siguientes "
                              "no se procesaron.")
        return self.detenido

    def resumen(self):
        """Líneas para mostrar: los errores idénticos se agrupan en una sola."""
        grupos = {}
        for etiqueta, mensaje in self.detalles:
            grupos.setdefault(mensaje, []).append(etiqueta)
        lineas = []
        for mensaje, etiquetas in grupos.items():
            if len(etiquetas) == 1:
                lineas.append(f"{etiquetas[0]}: {mensaje}")
            else:
                lineas.append(f"{len(etiquetas)} partes con el mismo error "
                              f"({etiquetas[0]} … {etiquetas[-1]}): {mensaje}")
        if self.detenido:
            lineas.append(f"Se detuvo tras {self.maximo} fallos seguidos; las partes siguientes "
                          "no se procesaron.")
        return lineas