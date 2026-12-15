# backend/llm.py
# ─────────────────────────────────────────────────────────────────────
# Capa única para hablar con la IA desde el backend.
#
# Proveedores (los mismos de creador_dataset.py + IA local):
#   groq       → GROQ_API_KEY      (modelo: GROQ_MODEL)
#   gemini     → GEMINI_API_KEY    (modelo: GEMINI_MODEL)
#   anthropic  → ANTHROPIC_API_KEY (modelo: ANTHROPIC_MODEL)
#   local      → Ollama o LM Studio en tu máquina, sin clave
#                LOCAL_LLM_URL      (def. http://localhost:11434)
#                LOCAL_LLM_FORMATO  "ollama" (def.) | "openai"  (LM Studio, llama.cpp)
#                LOCAL_LLM_MODEL    modelo por defecto (si no, el primero instalado)
#                LOCAL_LLM_NUM_CTX  contexto en Ollama (def. 8192)
#                LOCAL_LLM_THINK    "true" para activar el razonamiento en Ollama (apagado por defecto)
#
# Las claves viven SOLO en el servidor (variables de entorno o un archivo
# .env en la raíz del proyecto), nunca en el navegador.
# ─────────────────────────────────────────────────────────────────────

import json
import os
import re
import urllib.error
import urllib.request
from typing import Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── .env sencillo (sin dependencias) ─────────────────────────────────
def cargar_env(ruta: Optional[str] = None) -> None:
    """Lee KEY=valor de .env sin pisar las variables ya definidas en el entorno."""
    ruta = ruta or os.path.join(PROJECT_ROOT, ".env")
    if not os.path.isfile(ruta):
        return
    with open(ruta, "r", encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            if linea.startswith("export "):
                linea = linea[len("export "):]
            clave, valor = linea.split("=", 1)
            clave, valor = clave.strip(), valor.strip().strip('"').strip("'")
            if clave and clave not in os.environ:
                os.environ[clave] = valor


cargar_env()


class LLMError(Exception):
    """Error de la capa de IA. `codigo` es el HTTP que conviene devolver."""

    def __init__(self, mensaje: str, codigo: int = 502, estado: Optional[int] = None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.estado = estado      # HTTP que devolvió el proveedor, si lo hubo


# ── Configuración de proveedores ─────────────────────────────────────
PROVEEDORES = {
    "groq": {
        "nombre": "Groq",
        "formato": "openai",
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "modelo": "openai/gpt-oss-120b",
        "modelo_env": "GROQ_MODEL",
        "key_env": "GROQ_API_KEY",
        "key_url": "https://console.groq.com/keys",
        "local": False,
        # Mismos encabezados que usa creador_dataset.py para Groq
        "headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Origin": "https://console.groq.com",
            "Referer": "https://console.groq.com/",
        },
    },
    "gemini": {
        "nombre": "Google Gemini",
        "formato": "gemini",
        "url": "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
        "modelo": "gemini-3.8-flash",
        "modelo_env": "GEMINI_MODEL",
        "key_env": "GEMINI_API_KEY",
        "key_url": "https://aistudio.google.com/app/apikey",
        "local": False,
    },
    "anthropic": {
        "nombre": "Anthropic Claude",
        "formato": "anthropic",
        "url": "https://api.anthropic.com/v1/messages",
        "modelo": "claude-sonnet-5-5",
        "modelo_env": "ANTHROPIC_MODEL",
        "key_env": "ANTHROPIC_API_KEY",
        "key_url": "https://console.anthropic.com/settings/keys",
        "local": False,
    },
    "local": {
        "nombre": "IA local (Ollama / LM Studio)",
        "formato": None,            # se decide con LOCAL_LLM_FORMATO
        "modelo_env": "LOCAL_LLM_MODEL",
        "local": True,
    },
}


def _timeout(cfg: dict) -> int:
    var = "IA_TIMEOUT_LOCAL" if cfg.get("local") else "IA_TIMEOUT"
    defecto = "600" if cfg.get("local") else "180"
    try:
        return int(os.environ.get(var, defecto))
    except ValueError:
        return int(defecto)


def _local_base() -> str:
    return os.environ.get("LOCAL_LLM_URL", "http://localhost:11434").strip().rstrip("/")


def _local_formato() -> str:
    f = os.environ.get("LOCAL_LLM_FORMATO", "ollama").strip().lower()
    return f if f in ("ollama", "openai") else "ollama"


_MIMES_IMAGEN = {"image/jpeg", "image/png", "image/webp"}
_MODELO_OK = re.compile(r"^[A-Za-z0-9_.:/\-]{1,100}$")


def _validar_modelo(modelo: str) -> str:
    if not _MODELO_OK.match(modelo or ""):
        raise LLMError(f"Nombre de modelo no válido: {modelo!r}", 400)
    return modelo


# ── HTTP ─────────────────────────────────────────────────────────────
def _peticion(url: str, payload: Optional[dict], headers: dict, timeout: int, metodo: str = "POST") -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            cuerpo = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            cuerpo = ""
        # Nunca se incluye la URL ni los encabezados: podrían llevar la clave.
        raise LLMError(f"El proveedor de IA respondió con error {e.code}. {cuerpo}".strip(), 502, e.code)
    except urllib.error.URLError as e:
        raise LLMError(f"No se pudo conectar con el proveedor de IA: {e.reason}", 503)
    except TimeoutError:
        raise LLMError("El proveedor de IA tardó demasiado en responder.", 504)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise LLMError("El proveedor de IA devolvió una respuesta que no se pudo leer.", 502)


# ── Modelos locales ──────────────────────────────────────────────────
def listar_modelos_locales(timeout: int = 3) -> list:
    """Modelos instalados en el servidor local. Lanza LLMError si no responde."""
    base = _local_base()
    if _local_formato() == "ollama":
        data = _peticion(f"{base}/api/tags", None, {"Accept": "application/json"}, timeout, "GET")
        return [m.get("name") for m in data.get("models", []) if m.get("name")]
    ruta = "/models" if base.endswith("/v1") else "/v1/models"
    data = _peticion(f"{base}{ruta}", None, {"Accept": "application/json"}, timeout, "GET")
    return [m.get("id") for m in data.get("data", []) if m.get("id")]


def listar_proveedores() -> list:
    """Estado de cada proveedor, para que el frontend arme su selector."""
    salida = []
    for pid, cfg in PROVEEDORES.items():
        item = {"id": pid, "nombre": cfg["nombre"], "local": cfg["local"],
                "disponible": False, "motivo": "", "modelos": [], "modelo_por_defecto": ""}
        if cfg["local"]:
            item["url"] = _local_base()
            try:
                modelos = listar_modelos_locales()
                item["modelos"] = modelos
                item["modelo_por_defecto"] = os.environ.get("LOCAL_LLM_MODEL", "").strip() or (modelos[0] if modelos else "")
                item["disponible"] = bool(modelos)
                if not modelos:
                    item["motivo"] = "El servidor local responde pero no tiene modelos instalados."
            except LLMError:
                item["motivo"] = f"No se detecta el servidor local en {_local_base()}. ¿Está encendido Ollama / LM Studio?"
        else:
            item["modelo_por_defecto"] = _modelo_por_defecto(cfg)
            item["modelos"] = [item["modelo_por_defecto"]]
            if os.environ.get(cfg["key_env"], "").strip():
                item["disponible"] = True
            else:
                item["motivo"] = f"Falta {cfg['key_env']} en el servidor."
        salida.append(item)
    return salida


def _modelo_por_defecto(cfg: dict) -> str:
    return os.environ.get(cfg.get("modelo_env", ""), "").strip() or cfg.get("modelo", "")


# ── Limpieza de respuestas ───────────────────────────────────────────
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def limpiar_respuesta(texto: str) -> str:
    """Quita los bloques <think>…</think> que emiten los modelos con razonamiento (Qwen3, etc.)."""
    texto = _THINK.sub("", texto or "")
    if re.search(r"<think>", texto, re.I):          # razonamiento cortado por max_tokens
        texto = re.split(r"<think>", texto, flags=re.I)[0]
    return texto.strip()


def extraer_json(texto: str):
    """Saca el primer JSON válido de la respuesta aunque venga con ```json o texto alrededor."""
    texto = limpiar_respuesta(texto)
    texto = re.sub(r"```(?:json)?", "", texto, flags=re.I)
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\{\[]", texto):
        try:
            obj, _ = dec.raw_decode(texto[m.start():])
            return obj
        except json.JSONDecodeError:
            continue
    raise ValueError("La respuesta de la IA no contiene un JSON válido.")


def _contenido_openai(texto: str, imagenes: Optional[list]):
    if not imagenes:
        return texto
    return [{"type": "text", "text": texto}] + [
        {"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['b64']}"}} for i in imagenes
    ]


# ── Llamada principal ────────────────────────────────────────────────
def _extra_razonamiento(modelo: str) -> dict:
    # Igual que creador_dataset.py: evita que Groq gaste los tokens "pensando".
    if modelo.startswith("qwen/qwen3"):
        return {"reasoning_effort": "none"}
    if modelo.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "low"}
    return {}


def es_repeticion(e: "LLMError") -> bool:
    """Ollama / llama.cpp abortan la generación cuando el modelo se queda repitiendo el mismo texto:
    «prediction aborted, token repeat limit reached» (HTTP 500)."""
    msg = str(e).lower()
    return e.estado == 500 and ("repeat" in msg or "aborted" in msg)


def completar(
    mensajes: list,
    proveedor: str,
    modelo: Optional[str] = None,
    sistema: Optional[str] = None,
    temperatura: float = 0.3,
    max_tokens: int = 2500,
    imagenes: Optional[list] = None,
    opciones_local: Optional[dict] = None,
) -> dict:
    """
    Igual que _completar, pero con los modelos LOCALES reintenta si se atoran repitiendo texto:
    sube la temperatura y la penalización por repetición en cada intento (3 intentos en total).
    """
    intentos = [(temperatura, opciones_local)]
    if PROVEEDORES.get(proveedor, {}).get("local"):
        base = dict(opciones_local or {})
        intentos += [
            (min(temperatura + 0.3, 1.0), {**base, "repeat_penalty": 1.2}),
            (min(temperatura + 0.6, 1.0), {**base, "repeat_penalty": 1.3, "repeat_last_n": 256}),
        ]
    ultimo = None
    for temp, extra in intentos:
        try:
            return _completar(mensajes, proveedor, modelo, sistema, temp, max_tokens, imagenes, extra)
        except LLMError as e:
            if not es_repeticion(e):
                raise
            ultimo = e
    raise LLMError(f"El modelo se atoró repitiendo texto en {len(intentos)} intentos seguidos. {ultimo}", 502, 500)


_OPCIONES_LOCAL_OK = ("repeat_penalty", "repeat_last_n", "top_p", "top_k")


def _completar(
    mensajes: list,
    proveedor: str,
    modelo: Optional[str] = None,
    sistema: Optional[str] = None,
    temperatura: float = 0.3,
    max_tokens: int = 2500,
    imagenes: Optional[list] = None,
    opciones_local: Optional[dict] = None,
) -> dict:
    """
    mensajes: [{"rol": "usuario" | "asistente", "texto": "..."}]
    imagenes: [{"mime": "image/jpeg", "b64": "<base64>"}], se adjuntan al ÚLTIMO mensaje
              (que debe ser del usuario). Requiere un modelo con visión.
    Devuelve {"texto", "proveedor", "modelo"}.
    """
    cfg = PROVEEDORES.get(proveedor)
    if cfg is None:
        raise LLMError(f"Proveedor desconocido: {proveedor!r}. Opciones: {sorted(PROVEEDORES)}", 400)
    if not mensajes:
        raise LLMError("No hay mensajes que enviar a la IA.", 400)
    if imagenes:
        if mensajes[-1]["rol"] != "usuario":
            raise LLMError("Las imágenes se adjuntan a un mensaje del usuario.", 400)
        for im in imagenes:
            if not isinstance(im, dict) or im.get("mime") not in _MIMES_IMAGEN or not im.get("b64"):
                raise LLMError(f"Imagen no válida: usa {{'mime': {sorted(_MIMES_IMAGEN)}, 'b64': ...}}.", 400)

    timeout = _timeout(cfg)

    # ---- IA local ---------------------------------------------------
    if cfg["local"]:
        modelo = modelo or os.environ.get("LOCAL_LLM_MODEL", "").strip()
        if not modelo:
            try:
                instalados = listar_modelos_locales()
            except LLMError:
                raise LLMError(f"No se detecta el servidor local en {_local_base()}.", 503)
            if not instalados:
                raise LLMError("El servidor local no tiene modelos instalados.", 503)
            modelo = instalados[0]
        _validar_modelo(modelo)
        base = _local_base()
        msgs = ([{"role": "system", "content": sistema}] if sistema else []) + [
            {"role": "user" if m["rol"] == "usuario" else "assistant", "content": m["texto"]} for m in mensajes
        ]
        if imagenes and _local_formato() == "ollama":
            msgs[-1]["images"] = [i["b64"] for i in imagenes]               # formato nativo de Ollama
        elif imagenes:
            msgs[-1]["content"] = _contenido_openai(msgs[-1]["content"], imagenes)
        if _local_formato() == "ollama":
            # El razonamiento viene APAGADO por defecto: en Qwen3 / Gemma el modelo gasta los
            # tokens "pensando" y la respuesta llega vacía. Para activarlo: LOCAL_LLM_THINK=true
            razona = os.environ.get("LOCAL_LLM_THINK", "false").strip().lower() in ("true", "1", "si", "sí")
            payload = {
                "model": modelo, "messages": msgs, "stream": False, "think": razona,
                "options": {
                    "temperature": temperatura,
                    "num_predict": max_tokens,
                    "num_ctx": int(os.environ.get("LOCAL_LLM_NUM_CTX", "8192")),
                },
            }
            for k in _OPCIONES_LOCAL_OK:                        # sólo opciones conocidas
                if opciones_local and k in opciones_local:
                    payload["options"][k] = opciones_local[k]
            cab = {"Content-Type": "application/json"}
            try:
                data = _peticion(f"{base}/api/chat", payload, cab, timeout)
            except LLMError as e:
                # Modelos sin soporte de razonamiento rechazan el campo "think": se reintenta sin él.
                if e.estado == 400 and "think" in str(e).lower():
                    payload.pop("think", None)
                    data = _peticion(f"{base}/api/chat", payload, cab, timeout)
                else:
                    raise
            msg_ia = data.get("message") or {}
            texto = msg_ia.get("content", "")
            if not limpiar_respuesta(texto) and (msg_ia.get("thinking") or "").strip():
                raise LLMError(
                    f"El modelo '{modelo}' gastó todos los tokens razonando y no llegó a responder. "
                    "Usa LOCAL_LLM_THINK=false (valor por defecto) o prueba con otro modelo.", 502)
        else:
            ruta = "/chat/completions" if base.endswith("/v1") else "/v1/chat/completions"
            payload = {"model": modelo, "messages": msgs, "temperature": temperatura, "max_tokens": max_tokens}
            data = _peticion(f"{base}{ruta}", payload, {"Content-Type": "application/json"}, timeout)
            texto = data["choices"][0]["message"]["content"]

    # ---- Proveedores en la nube ------------------------------------
    else:
        api_key = os.environ.get(cfg["key_env"], "").strip()
        if not api_key:
            raise LLMError(
                f"Falta {cfg['key_env']} en el servidor. Obtén una clave en {cfg['key_url']} "
                f"y defínela como variable de entorno o en el archivo .env.", 503)
        modelo = _validar_modelo(modelo or _modelo_por_defecto(cfg))
        fmt = cfg["formato"]

        if fmt == "openai":
            msgs = ([{"role": "system", "content": sistema}] if sistema else []) + [
                {"role": "user" if m["rol"] == "usuario" else "assistant", "content": m["texto"]} for m in mensajes
            ]
            if imagenes:
                msgs[-1]["content"] = _contenido_openai(msgs[-1]["content"], imagenes)
            payload = {"model": modelo, "messages": msgs, "temperature": temperatura,
                       "max_tokens": max_tokens, **_extra_razonamiento(modelo)}
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}",
                       "Accept": "application/json", **cfg.get("headers", {})}
            data = _peticion(cfg["url"], payload, headers, timeout)
            texto = data["choices"][0]["message"]["content"]

        elif fmt == "gemini":
            payload = {
                "contents": [{"role": "user" if m["rol"] == "usuario" else "model",
                              "parts": [{"text": m["texto"]}]} for m in mensajes],
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperatura},
            }
            if imagenes:
                payload["contents"][-1]["parts"] += [
                    {"inline_data": {"mime_type": i["mime"], "data": i["b64"]}} for i in imagenes]
            if sistema:
                payload["systemInstruction"] = {"parts": [{"text": sistema}]}
            # La clave va en un encabezado, no en la URL, para que no aparezca en logs ni errores.
            headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
            data = _peticion(cfg["url"].format(modelo=modelo), payload, headers, timeout)
            try:
                texto = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            except (KeyError, IndexError):
                raise LLMError("Gemini no devolvió texto (¿respuesta bloqueada por sus filtros?).", 502)

        elif fmt == "anthropic":
            payload = {"model": modelo, "max_tokens": max_tokens, "temperature": temperatura,
                       "messages": [{"role": "user" if m["rol"] == "usuario" else "assistant",
                                     "content": m["texto"]} for m in mensajes]}
            if imagenes:
                ultimo = payload["messages"][-1]
                ultimo["content"] = [
                    {"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["b64"]}}
                    for i in imagenes] + [{"type": "text", "text": ultimo["content"]}]
            if sistema:
                payload["system"] = sistema
            headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01",
                       "x-api-key": api_key}
            data = _peticion(cfg["url"], payload, headers, timeout)
            texto = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        else:  # pragma: no cover
            raise LLMError(f"Formato no soportado: {fmt}", 500)

    texto = limpiar_respuesta(texto)
    if not texto:
        raise LLMError(
            "La IA devolvió una respuesta vacía. Si usas un modelo con razonamiento (Qwen3, etc.) "
            "prueba con LOCAL_LLM_THINK=false o sube max_tokens.", 502)
    return {"texto": texto, "proveedor": proveedor, "modelo": modelo}