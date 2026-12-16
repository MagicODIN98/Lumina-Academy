
// api_service.js — Cliente del backend Lumina Academy
// Detecta automáticamente el entorno de ejecución.

// ======================================================
// CONFIGURACIÓN DE LA API
// ======================================================

const API_BASE = (() => {
  // Priorizar una URL configurada explícitamente.
  if (
    typeof window !== "undefined" &&
    window.__CRYSTAL_API_URL__
  ) {
    return window.__CRYSTAL_API_URL__;
  }

  // GitHub Codespaces.
  if (
    typeof window !== "undefined" &&
    window.location.hostname.endsWith(".app.github.dev")
  ) {
    return window.location.origin;
  }

  // Entorno de desarrollo local.
  return "http://localhost:8000";
})();

// ======================================================
// CLIENTE HTTP
// ======================================================

/**
 * Helper genérico para llamadas a la API.
 * Lanza un Error con el mensaje del servidor
 * si la respuesta no es correcta.
 */
async function _fetch(path, options = {}) {
  const url = `${API_BASE}${path}`;
  let response;

  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
      },
      ...options,
    });
  } catch (err) {
    // Cancelación solicitada por el usuario.
    if (err && err.name === "AbortError") {
      throw err;
    }

    throw new Error(
      `No se pudo conectar con el servidor (${API_BASE}). ¿Está encendido uvicorn?`
    );
  }

  if (!response.ok) {
    let mensaje = `Error ${response.status}`;

    try {
      const body = await response.json();
      const d = body.detail;

      if (Array.isArray(d)) {
        // Errores de validación de FastAPI.
        mensaje = d
          .map((e) => e.msg || JSON.stringify(e))
          .join("; ");
      } else {
        mensaje =
          d ||
          body.message ||
          JSON.stringify(body);
      }
    } catch (_) {
      // Utilizar el mensaje genérico.
    }

    throw new Error(mensaje);
  }

  return response.json();
}

// ======================================================
// ESTADO DEL SERVIDOR
// ======================================================

/**
 * Verifica que la API esté activa.
 * @returns {Promise<{
 * status: string,
 * modelo_activo: boolean,
 * total_preguntas: number
 * }>}
 */
export async function checkHealth() {
  return _fetch("/health");
}

// ======================================================
// GENERACIÓN Y EVALUACIÓN DE EXÁMENES
// ======================================================

/**
 * Genera un examen con preguntas del dataset.
 *
 * @param {object} params
 * @param {string} params.universidad
 * @param {string} [params.area]
 * @param {number} [params.total=10]
 * @param {string} [params.nivel="mixto"]
 * @param {string} [params.modo="practica"]
 *
 * Nivel:
 * "facil" | "medio" | "dificil" | "mixto"
 *
 * Modo:
 * "practica" | "simulacro"
 */
export async function generarExamen({
  universidad,
  area = null,
  total = 10,
  nivel = "mixto",
  modo = "practica",
}) {
  return _fetch("/generar-examen", {
    method: "POST",
    body: JSON.stringify({
      universidad,
      area,
      total,
      nivel,
      modo,
    }),
  });
}

/**
 * Envía las respuestas del usuario y obtiene
 * la corrección del examen.
 *
 * @param {Object.<string, string>} respuestas
 * Mapa: { id_pregunta: "A" }
 *
 * @returns {Promise<{
 * resultados: Array,
 * total: number,
 * correctas: number,
 * incorrectas: number
 * }>}
 */
export async function verificarRespuestas(respuestas) {
  return _fetch("/verificar-respuestas", {
    method: "POST",
    body: JSON.stringify({
      respuestas,
    }),
  });
}

// ======================================================
// MODELO DE INTELIGENCIA ARTIFICIAL
// ======================================================

/**
 * Predice dificultad, universidad y área
 * de una pregunta utilizando el modelo IA.
 *
 * Requiere el archivo modelo.pth.
 *
 * @param {string} texto
 * @returns {Promise<{
 * dificultad: number,
 * universidad: string,
 * area: string
 * }>}
 */
export async function predecirPregunta(texto) {
  return _fetch("/predict", {
    method: "POST",
    body: JSON.stringify({
      pregunta: texto,
    }),
  });
}

// ======================================================
// UNIVERSIDADES Y ÁREAS ACADÉMICAS
// ======================================================

/**
 * Lista las universidades disponibles en el dataset.
 *
 * @returns {Promise<{universidades: string[]}>}
 */
export async function listarUniversidades() {
  return _fetch("/universidades");
}

/**
 * Lista las áreas disponibles.
 * Opcionalmente se filtran por universidad.
 *
 * @param {string} [universidad]
 * @returns {Promise<{areas: string[]}>}
 */
export async function listarAreas(universidad = "") {
  const qs = universidad
    ? `?universidad=${encodeURIComponent(universidad)}`
    : "";

  return _fetch(`/areas${qs}`);
}

// ======================================================
// MODO TUTOR
// Backend: backend/tutor.py
// ======================================================

// Las llamadas que utilizan inteligencia artificial
// pueden tardar varios minutos con modelos locales.
// Se conserva AbortSignal para permitir su cancelación.

/**
 * Obtiene los proveedores de inteligencia artificial,
 * su estado y los modelos instalados.
 */
export async function tutorProveedores() {
  return _fetch("/tutor/proveedores");
}

/**
 * Obtiene las materias y su peso en el examen
 * según las reglas oficiales.
 */
export async function tutorMaterias(
  universidad,
  area = null
) {
  const qs = new URLSearchParams({
    universidad,
    ...(area ? { area } : {}),
  });

  return _fetch(`/tutor/materias?${qs}`);
}

/**
 * Obtiene el plan de estudio con el contenido
 * que ya fue generado.
 */
export async function tutorPlan({
  universidad,
  area = null,
  modo = "curso",
  materia = null,
  fuente = "auto",
}) {
  return _fetch("/tutor/plan", {
    method: "POST",
    body: JSON.stringify({
      universidad,
      area,
      modo,
      materia,
      fuente,
    }),
  });
}

/**
 * Obtiene el temario de una materia.
 */
export async function tutorTemario(params, signal) {
  return _fetch("/tutor/temario", {
    method: "POST",
    body: JSON.stringify(params),
    signal,
  });
}

/**
 * Obtiene una lección y preguntas de práctica
 * relacionadas con el tema seleccionado.
 */
export async function tutorLeccion(params, signal) {
  return _fetch("/tutor/leccion", {
    method: "POST",
    body: JSON.stringify(params),
    signal,
  });
}

/**
 * Envía un turno de conversación al tutor.
 *
 * mensajes: [
 *   { rol: "usuario", texto: "..." },
 *   { rol: "asistente", texto: "..." }
 * ]
 */
export async function tutorChat(params, signal) {
  return _fetch("/tutor/chat", {
    method: "POST",
    body: JSON.stringify(params),
    signal,
  });
}
