// api_service.js — Cliente del backend CRYSTAL
// Detecta automáticamente si la API corre en local o en producción

const API_BASE = (() => {
  // Si hay una variable de entorno configurada (p. ej. en un bundler) úsala
  if (typeof window !== "undefined" && window.__CRYSTAL_API_URL__) {
    return window.__CRYSTAL_API_URL__;
  }
  // En local siempre apuntamos a FastAPI en el puerto 8000
  // En producción cambia esto a tu URL de Railway / Render / etc.
  return "http://localhost:8000";
})();

/**
 * Helper genérico para llamadas a la API.
 * Lanza un Error con el mensaje del servidor si la respuesta no es OK.
 */
async function _fetch(path, options = {}) {
  const url = `${API_BASE}${path}`;
  let response;
  try {
    response = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch (err) {
    if (err && err.name === "AbortError") throw err;   // cancelado por el usuario
    throw new Error(`No se pudo conectar con el servidor (${API_BASE}). ¿Está encendido uvicorn?`);
  }

  if (!response.ok) {
    let mensaje = `Error ${response.status}`;
    try {
      const body = await response.json();
      const d = body.detail;
      if (Array.isArray(d)) {                         // errores de validación de FastAPI
        mensaje = d.map((e) => e.msg || JSON.stringify(e)).join("; ");
      } else {
        mensaje = d || body.message || JSON.stringify(body);
      }
    } catch (_) {
      // No se pudo parsear el cuerpo — usar mensaje genérico
    }
    throw new Error(mensaje);
  }

  return response.json();
}

/**
 * Verifica que la API esté activa.
 * @returns {Promise<{status: string, modelo_activo: boolean, total_preguntas: number}>}
 */
export async function checkHealth() {
  return _fetch("/health");
}

/**
 * Genera un examen con preguntas del dataset.
 * @param {object} params
 * @param {string} params.universidad  - Código de la universidad (ej. "UNAM")
 * @param {string} [params.area]       - Área académica (opcional)
 * @param {number} [params.total=10]   - Número de preguntas
 * @param {string} [params.nivel="mixto"] - "facil" | "medio" | "dificil" | "mixto"
 * @param {string} [params.modo="practica"] - "practica" (total proporcional) | "simulacro" (examen oficial completo)
 * @returns {Promise<{preguntas: Array, total: number, reglas_aplicadas: boolean, meta?: object, aviso?: string}>}
 */
export async function generarExamen({ universidad, area = null, total = 10, nivel = "mixto", modo = "practica" }) {
  return _fetch("/generar-examen", {
    method: "POST",
    body: JSON.stringify({ universidad, area, total, nivel, modo }),
  });
}

/**
 * Envía las respuestas del usuario y obtiene la corrección.
 * @param {Object.<string, string>} respuestas - Mapa { id_pregunta: "A" }
 * @returns {Promise<{resultados: Array, total: number, correctas: number, incorrectas: number}>}
 */
export async function verificarRespuestas(respuestas) {
  return _fetch("/verificar-respuestas", {
    method: "POST",
    body: JSON.stringify({ respuestas }),
  });
}

/**
 * Predice dificultad, universidad y área de una pregunta usando el modelo IA.
 * Requiere que el modelo esté entrenado (modelo.pth).
 * @param {string} texto - Texto de la pregunta
 * @returns {Promise<{dificultad: number, universidad: string, area: string}>}
 */
export async function predecirPregunta(texto) {
  return _fetch("/predict", {
    method: "POST",
    body: JSON.stringify({ pregunta: texto }),
  });
}

/**
 * Lista las universidades disponibles en el dataset.
 * @returns {Promise<{universidades: string[]}>}
 */
export async function listarUniversidades() {
  return _fetch("/universidades");
}

/**
 * Lista las áreas disponibles (opcionalmente filtradas por universidad).
 * @param {string} [universidad]
 * @returns {Promise<{areas: string[]}>}
 */
export async function listarAreas(universidad = "") {
  const qs = universidad ? `?universidad=${encodeURIComponent(universidad)}` : "";
  return _fetch(`/areas${qs}`);
}

// ══════════════════════════════════════════════════════════════════════
// MODO TUTOR  (backend/tutor.py)
// Las llamadas que usan IA pueden tardar minutos con modelos locales:
// reciben un AbortSignal para poder cancelarlas.
// ══════════════════════════════════════════════════════════════════════

/** Proveedores de IA, su estado y los modelos instalados (local). */
export async function tutorProveedores() {
  return _fetch("/tutor/proveedores");
}

/** Materias y peso en el examen según las reglas oficiales. */
export async function tutorMaterias(universidad, area = null) {
  const qs = new URLSearchParams({ universidad, ...(area ? { area } : {}) });
  return _fetch(`/tutor/materias?${qs}`);
}

/** Plan de estudio con lo que ya está generado (no usa IA). */
export async function tutorPlan({ universidad, area = null, modo = "curso", materia = null, fuente = "auto" }) {
  return _fetch("/tutor/plan", {
    method: "POST",
    body: JSON.stringify({ universidad, area, modo, materia, fuente }),
  });
}

/** Temario de una materia (la IA lo arma la primera vez). */
export async function tutorTemario(params, signal) {
  return _fetch("/tutor/temario", { method: "POST", body: JSON.stringify(params), signal });
}

/** Lección de un tema + preguntas de práctica del dataset. */
export async function tutorLeccion(params, signal) {
  return _fetch("/tutor/leccion", { method: "POST", body: JSON.stringify(params), signal });
}

/** Un turno de conversación con el tutor. `mensajes`: [{rol: "usuario"|"asistente", texto}] */
export async function tutorChat(params, signal) {
  return _fetch("/tutor/chat", { method: "POST", body: JSON.stringify(params), signal });
}