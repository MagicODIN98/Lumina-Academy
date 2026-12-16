import { renderTrend, confirmExamSubmit } from "./performance-ui.js";

/* ======================================================
   LUMINA ACADEMY
   Lógica del examen y análisis de rendimiento
   ====================================================== */

import {
  generarExamen,
  verificarRespuestas,
  checkHealth,
} from "../js/api_service.js";

import {
  saveExamResult,
  loadExamHistory
} from "./exam-history.js";

// ======================================================
// CONFIGURACIÓN
// ======================================================

const examParams = new URLSearchParams(window.location.search);

const returnPage =
  examParams.get("origen") === "examenes"
    ? "examenes.html"
    : "dashboard.html";

const returnLabel =
  returnPage === "examenes.html"
    ? "Volver a exámenes"
    : "Volver al dashboard";

let preguntas = [];

let contextoExamen = {
  universidad: null,
  area: null
};

const LETRAS = ["A", "B", "C", "D"];

const estado = {
  preguntaActual: 0,
  respuestas: [],
  respondidas: 0,
  correctas: 0,
  incorrectas: 0,
  tiempoInicio: null,
  tiempoTranscurrido: 0,
  cronometroId: null,
  testCompletado: false,
  resultadosIA: [],
};

// ======================================================
// UTILIDADES
// ======================================================

function $(id) {
  return document.getElementById(id);
}

function mostrarToast(msg, duracion = 3000) {

  let toast = $("toast");

  if (!toast) {

    toast = document.createElement("div");
    toast.id = "toast";

    Object.assign(toast.style, {
      position: "fixed",
      bottom: "2rem",
      left: "50%",
      transform: "translateX(-50%)",
      background: "var(--accent)",
      color: "var(--on-accent)",
      padding: "1rem 1.5rem",
      borderRadius: "6px",
      border: "1px solid var(--border)",
      zIndex: "1100",
      display: "none",
      fontFamily: "Epilogue, sans-serif",
      fontSize: "0.9rem",
      maxWidth: "90vw",
      textAlign: "center",
    });

    document.body.appendChild(toast);

  }

  toast.textContent = msg;
  toast.style.display = "block";

  clearTimeout(toast._timer);

  toast._timer = setTimeout(() => {
    toast.style.display = "none";
  }, duracion);

}

function abrirModal(id) {

  const modal = $(id);

  if (modal) {
    modal.classList.add("active");
    modal.querySelector("button")?.focus();
  }

}

function cerrarModal(id) {

  const modal = $(id);

  if (modal) {
    modal.classList.remove("active");
  }

}

function pad(n) {
  return String(n).padStart(2, "0");
}

// ======================================================
// CRONÓMETRO
// ======================================================

function iniciarCronometro() {

  estado.tiempoInicio = Date.now();

  estado.cronometroId = setInterval(() => {

    estado.tiempoTranscurrido = Math.floor(
      (Date.now() - estado.tiempoInicio) / 1000
    );

    actualizarCronometro();

  }, 500);

}

function actualizarCronometro() {

  const mins = Math.floor(
    estado.tiempoTranscurrido / 60
  );

  const segs = estado.tiempoTranscurrido % 60;

  const el = $("timerDisplay");

  if (el) {
    el.textContent = `${pad(mins)}:${pad(segs)}`;
  }

}

function detenerCronometro() {
  clearInterval(estado.cronometroId);
}

// ======================================================
// CARGAR PREGUNTAS
// ======================================================

function cargarPregunta() {

  if (!preguntas.length) return;

  const pregunta = preguntas[estado.preguntaActual];
  const container = $("optionsContainer");

  const qText = $("questionText");

  if (qText) {
    qText.textContent = pregunta.pregunta || "(sin texto)";
  }

  const qNum = $("questionNum");

  if (qNum) {
    qNum.textContent =
      `Pregunta ${estado.preguntaActual + 1} de ${preguntas.length}`;
  }

  const difLabel = difficultyLabel(pregunta.dificultad);
  const badge = $("difficultyBadge");

  if (badge) {
    badge.textContent = difLabel;
  }

  // Mostrar opciones.

  if (container) {

    container.innerHTML = "";

    const letras = ["A", "B", "C", "D"];

    (pregunta.opciones || []).forEach((opcion, idx) => {

      const div = document.createElement("button");

      div.type = "button";
      div.className = "option";
      div.dataset.idx = idx;

      if (estado.testCompletado) {

        div.classList.add("answered");

        const resIA = estado.resultadosIA.find(
          r => String(r.id) === String(pregunta.id)
        );

        if (resIA) {

          const letraCorrecta = resIA.respuesta_correcta;
          const idxCorrecto = letras.indexOf(letraCorrecta);

          if (idx === idxCorrecto) {

            div.classList.add("correct");

          } else if (
            idx === estado.respuestas[estado.preguntaActual]
          ) {

            div.classList.add("incorrect");

          }

        }

      } else {

        if (
          estado.respuestas[estado.preguntaActual] === idx
        ) {
          div.classList.add("selected");
        }

      }

      const letter = document.createElement("span");

      letter.className = "option-letter";
      letter.textContent = letras[idx] || "?";

      const text = document.createElement("span");

      text.className = "option-text";
      text.textContent = opcion;

      div.append(letter, text);

      div.setAttribute(
        "aria-pressed",
        String(
          estado.respuestas[estado.preguntaActual] === idx
        )
      );

      if (!estado.testCompletado) {

        div.addEventListener("click", () => {
          seleccionarRespuesta(idx);
        });

      }

      container.appendChild(div);

    });

  }

  renderRevision(pregunta);

  // Actualizar barra de progreso.

  const pct =
    ((estado.preguntaActual + 1) / preguntas.length) * 100;

  const fill = $("progressFill");

  if (fill) {
    fill.style.width = `${pct}%`;
  }

  const small = $("progressSmall");

  if (small) {
    small.textContent =
      `${estado.preguntaActual + 1} / ${preguntas.length}`;
  }

  // Actualizar navegación.

  const btnPrev = $("btnPrev");
  const btnNext = $("btnNext");

  if (btnPrev) {
    btnPrev.disabled = estado.preguntaActual === 0;
  }

  if (btnNext) {
    btnNext.disabled =
      estado.preguntaActual === preguntas.length - 1;
  }

  actualizarIndicadores();

}

// ======================================================
// REVISIÓN DE RESPUESTAS
// ======================================================

function renderRevision(pregunta) {

  let caja = $("reviewBox");

  if (!estado.testCompletado) {

    if (caja) caja.remove();

    return;

  }

  if (!caja) {

    caja = document.createElement("div");

    caja.id = "reviewBox";
    caja.className = "review-box";

    $("optionsContainer").insertAdjacentElement(
      "afterend",
      caja
    );

  }

  caja.innerHTML = "";

  const res = estado.resultadosIA.find(
    r => String(r.id) === String(pregunta.id)
  );

  const msg = document.createElement("div");

  msg.className = "review-msg";

  caja.append(msg);

  if (res && !res.correcto) {

    msg.classList.add("mal");

    msg.textContent =
      `Fallaste esta pregunta. La correcta era la ${res.respuesta_correcta}.`;

    const b = document.createElement("button");

    b.type = "button";
    b.className = "btn-explain";
    b.textContent = "🎓 Explícame esta";

    b.addEventListener("click", () => {
      explicarEnTutor(pregunta, res);
    });

    caja.append(b);

  } else if (res) {

    msg.classList.add("bien");
    msg.textContent = "¡Correcta!";

  } else {

    msg.textContent = "No respondiste esta pregunta.";

  }

  const r = document.createElement("button");

  r.type = "button";
  r.className = "btn-resumen";
  r.textContent = "Ver resumen";

  r.addEventListener("click", () => {
    abrirModal("modalResult");
  });

  caja.append(r);

}

// ======================================================
// INTEGRACIÓN CON EL TUTOR
// ======================================================

function explicarEnTutor(pregunta, res) {

  const idx = estado.preguntaActual;
  const marcada = estado.respuestas[idx];

  const carga = {
    id: pregunta.id,
    pregunta: String(pregunta.pregunta || ""),
    opciones: (pregunta.opciones || []).map(String),

    marcada:
      marcada !== null && marcada !== undefined
        ? LETRAS[marcada]
        : null,

    correcta: res.respuesta_correcta,
    materia: pregunta.materia || null,
    tema: pregunta.tema || null,
    universidad: contextoExamen.universidad,
    area: contextoExamen.area,
    creado: Date.now(),
  };

  try {

    sessionStorage.setItem(
      "tutor_explicar_v1",
      JSON.stringify(carga)
    );

  } catch (_) {

    mostrarToast(
      "No se pudo abrir el tutor desde aquí. Ábrelo desde el dashboard."
    );

    return;

  }

  window.location.href = "tutor.html";

}

// ======================================================
// SELECCIÓN DE RESPUESTAS
// ======================================================

function seleccionarRespuesta(idx) {

  if (
    !preguntas.length ||
    estado.testCompletado ||
    $("btnSubmit")?.disabled ||
    idx >= (
      preguntas[estado.preguntaActual]?.opciones?.length || 0
    )
  ) {
    return;
  }

  if (
    estado.respuestas[estado.preguntaActual] === null
  ) {
    estado.respondidas++;
  }

  estado.respuestas[estado.preguntaActual] = idx;

  actualizarEstadisticas();
  cargarPregunta();
  generarIndicadores();

}

// ======================================================
// INDICADORES DE NAVEGACIÓN
// ======================================================

function generarIndicadores() {

  const container = $("questionIndicator");

  if (!container) return;

  container.innerHTML = "";

  preguntas.forEach((_, idx) => {

    const btn = document.createElement("button");

    btn.className = "q-indicator-btn";
    btn.textContent = idx + 1;
    btn.dataset.idx = idx;

    if (idx === estado.preguntaActual) {
      btn.classList.add("current");
    }

    if (estado.respuestas[idx] !== null) {
      btn.classList.add("answered");
    }

    btn.addEventListener("click", () => {

      estado.preguntaActual = idx;
      cargarPregunta();

    });

    container.appendChild(btn);

  });

}

function actualizarIndicadores() {

  document.querySelectorAll(".q-indicator-btn")
    .forEach((btn, idx) => {

      btn.classList.toggle(
        "current",
        idx === estado.preguntaActual
      );

      btn.classList.toggle(
        "answered",
        estado.respuestas[idx] !== null
      );

    });

}

// ======================================================
// ESTADÍSTICAS GENERALES
// ======================================================

function actualizarEstadisticas() {

  const set = (id, val) => {

    const el = $(id);

    if (el) el.textContent = val;

  };

  set("answered", estado.respondidas);

  set(
    "remaining",
    preguntas.length - estado.respondidas
  );

  set("correct", estado.correctas);
  set("incorrect", estado.incorrectas);

}

<<<<<<< HEAD
// ── Resumen de rendimiento por tema ──────────────────────────────────────
function resumirRendimientoPorTema() {
  const resultadosPorId = new Map(
    estado.resultadosIA.map(resultado => [String(resultado.id), resultado])
  );

  const resumen = new Map();

  preguntas.forEach((pregunta, index) => {
    const resultado = pregunta.id != null
      ? resultadosPorId.get(String(pregunta.id))
      : null;

    const nombreTema = String(
      pregunta.tema ||
      resultado?.tema ||
      pregunta.materia ||
      "Sin tema"
    ).trim();

    if (!resumen.has(nombreTema)) {
      resumen.set(nombreTema, {
        name: nombreTema,
        correct: 0,
        incorrect: 0,
        unanswered: 0,
        ungraded: 0,
        total: 0
      });
    }

    const tema = resumen.get(nombreTema);
    tema.total++;

    if (resultado) {
      if (resultado.correcto) {
        tema.correct++;
      } else {
        tema.incorrect++;
      }
    } else if (estado.respuestas[index] === null) {
      tema.unanswered++;
    } else {
      // La respuesta se envió, pero el backend no devolvió una evaluación.
      tema.ungraded++;
    }
  });

  return Array.from(resumen.values()).map(tema => ({
    ...tema,
    percentage: tema.total
      ? Math.round((tema.correct / tema.total) * 100)
      : 0
  }));
}

// ── Completar test ────────────────────────────────────────────────────────
async function completarTest() {
  const btnSubmit = $("btnSubmit");
  if (estado.testCompletado || btnSubmit?.disabled) return;
=======
// ======================================================
// CLASIFICACIÓN DE DIFICULTAD
// ======================================================

function difficultyLabel(value) {

  if (
    value == null ||
    String(value).trim() === ""
  ) {
    return "Sin clasificar";
  }

  const n = Number(value);

  if (
    !Number.isFinite(n) ||
    n < 0 ||
    n > 1
  ) {
    return "Sin clasificar";
  }

  if (n < 0.4) return "Fácil";
  if (n < 0.7) return "Media";

  return "Difícil";

}

// ======================================================
// CÁLCULO DE PORCENTAJES
// ======================================================

function percent(correct, total) {

  return total
    ? Math.round(correct * 100 / total)
    : 0;

}

function label(value, fallback) {

  return (
    typeof value === "string" &&
    value.trim()
  )
    ? value.trim()
    : fallback;

}

// ======================================================
// AGRUPACIÓN DE RESULTADOS
// ======================================================

function groupResults(key, rows) {

  const groups = new Map();

  for (const row of rows) {

    const name = key(row);

    const g = groups.get(name) || {
      name,
      total: 0,
      correct: 0,
      incorrect: 0,
      unanswered: 0
    };

    g.total++;
    g[row.status]++;

    groups.set(name, g);

  }

  return [...groups.values()];

}

// ======================================================
// CREACIÓN DE ELEMENTOS
// ======================================================

function element(tag, className, text) {

  const el = document.createElement(tag);

  if (className) {
    el.className = className;
  }

  if (text != null) {
    el.textContent = text;
  }

  return el;

}

// ======================================================
// GRÁFICAS DE RENDIMIENTO
// ======================================================

function renderBars(id, groups, emptyMessage) {

  const host = $(id);

  host.replaceChildren();

  if (!groups.length) {

    host.append(
      element("p", "empty-state", emptyMessage)
    );

    return;

  }

  for (const g of groups) {

    const pct = percent(g.correct, g.total);

    const row = element("div", "metric-row");

    const head = element("div", "metric-head");

    head.append(
      element("strong", "", g.name),
      element("span", "metric-value", `${pct}%`)
    );

    const track = element("div", "metric-track");
    const bar = element("div", "metric-fill");

    bar.style.width = `${pct}%`;

    track.append(bar);

    row.append(
      head,
      track,
      element(
        "small",
        "",
        `${g.correct}/${g.total} aciertos · ${g.incorrect} ${g.incorrect === 1 ? "error" : "errores"} · ${g.unanswered} sin responder`
      )
    );

    host.append(row);

  }

}

// ======================================================
// ANÁLISIS ACADÉMICO
// ======================================================

function renderAnalytics(current, previous) {

  const byId = new Map(
    estado.resultadosIA.map(
      r => [String(r.id), r]
    )
  );

  const rows = preguntas.map((q, i) => {

    const res = byId.get(String(q.id));

    return {

      subject: label(
        q.materia,
        "Sin materia registrada"
      ),

      topic: label(
        q.tema || res?.tema,
        ""
      ),

      difficulty: difficultyLabel(q.dificultad),

      status:
        estado.respuestas[i] === null
          ? "unanswered"
          : res?.correcto
            ? "correct"
            : "incorrect"

    };
>>>>>>> origin/main

  });

  const pct = percent(current.correct, current.total);

  $("scoreRing").style.setProperty(
    "--score",
    `${pct}%`
  );

  $("resultContext").textContent =
    `${current.university} · ${
      current.mode === "simulacro"
        ? "Simulacro"
        : "Práctica"
    }`;

  $("resultUnanswered").textContent =
    current.unanswered;

  // Mensaje de retroalimentación.

  $("resultFeedback").textContent =
    pct >= 80
      ? "¡Gran avance! Sigue practicando para consolidar lo aprendido."
      : pct >= 60
        ? "Vas por buen camino. Revisa tus errores para seguir avanzando."
        : "Cada práctica cuenta. Identifica tus áreas de mejora y vuelve a intentarlo.";

  // Rendimiento por materias.

  renderBars(
    "subjectStats",
    groupResults(r => r.subject, rows),
    "No hay datos por materia."
  );

  // Rendimiento por dificultad.

  const order = [
    "Fácil",
    "Media",
    "Difícil",
    "Sin clasificar"
  ];

  const difficulty = groupResults(
    r => r.difficulty,
    rows
  ).sort(
    (a, b) =>
      order.indexOf(a.name) - order.indexOf(b.name)
  );

  renderBars(
    "difficultyStats",
    difficulty,
    "No hay datos por dificultad."
  );

  // Detección de temas débiles.

  const known = rows.filter(r => r.topic);


    const topics = groupResults(
      r => r.topic.toLocaleLowerCase("es") ===
           r.subject.toLocaleLowerCase("es")
        ? r.topic
        : `${r.topic} · ${r.subject}`,
      known
    );

    current.breakdown = {
      subjects: groupResults(r => r.subject, rows),
      topics,
      difficulty
    };

    const weak = topics
    .filter(g => g.correct / g.total < 0.6)
    .sort(
      (a, b) =>
        a.correct / a.total - b.correct / b.total
    );

  renderBars(
    "weakTopics",
    weak,
    known.length
      ? "No hay temas registrados por debajo del 60 %."
      : "El dataset no aporta temas para este examen."
  );

  if (known.length < rows.length) {

    $("weakTopics").append(

      element(
        "p",
        "empty-state",
        `${rows.length - known.length} pregunta(s) sin tema registrado.`
      )

    );

  }

  // Evolución de los últimos cinco exámenes.

  const history = previous

    .filter(
      x =>
        x.university === current.university &&
        x.mode === current.mode
    )

    .sort(
      (a, b) => b.finishedAt - a.finishedAt
    )

    .slice(0, 4)

    .reverse();

  const attempts = [...history, current];


    const host = $("evolutionStats");

    renderTrend(host, attempts, true);

    if (weak.length) {
      $("weakTopics").append(
        element(
          "p",
          "study-tip",
          "Sugerencia: repasa " +
          weak.slice(0, 2)
              .map(g => g.name)
              .join(" y ") +
          " antes de tu próxima práctica."
        )
      );
    }


  const prev = history.at(-1);

  const delta = prev
    ? pct - percent(prev.correct, prev.total)
    : null;

  host.append(

    element(
      "p",
      "empty-state",
      delta === null

        ? "Completa otro examen para comparar tu evolución."

        : `Cambio frente al intento anterior: ${
            delta > 0 ? "+" : ""
          }${delta} puntos porcentuales.`
    )

  );

}

// ======================================================
// FINALIZAR EXAMEN
// ======================================================

async function completarTest() {

  const btnSubmit = $("btnSubmit");

  if (
    estado.testCompletado ||
    btnSubmit?.disabled
  ) {
    return;
  }

  const respuestasMap = {};

  const letras = ["A", "B", "C", "D"];

  preguntas.forEach((pregunta, idx) => {

    const selIdx = estado.respuestas[idx];

    if (
      selIdx !== null &&
      pregunta.id != null
    ) {

      respuestasMap[pregunta.id] = letras[selIdx];

    }

  });

  if (Object.keys(respuestasMap).length === 0) {

    mostrarToast("No respondiste ninguna pregunta");

    return;

  }

  if (btnSubmit) {

    btnSubmit.textContent = "Verificando...";
    btnSubmit.disabled = true;

  }

  try {

    // Evaluar respuestas mediante FastAPI.

    const resultado = await verificarRespuestas(
      respuestasMap
    );

    const evaluados = resultado.resultados ?? [];

    if (

      Object.keys(respuestasMap).some(

        id => !evaluados.some(

          r =>
            String(r.id) === id &&
            typeof r.correcto === "boolean"

        )

      )

    ) {

      throw new Error(
        "No se pudieron evaluar todas las respuestas. Intenta de nuevo."
      );

    }

    estado.resultadosIA = evaluados;

    estado.correctas =
      resultado.correctas ??
      estado.resultadosIA.filter(r => r.correcto).length;

    estado.incorrectas =
      resultado.incorrectas ??
      estado.resultadosIA.filter(r => !r.correcto).length;

    estado.testCompletado = true;

<<<<<<< HEAD
    // Registrar el tiempo exacto antes de detener el cronómetro.
    if (estado.tiempoInicio !== null) {
      estado.tiempoTranscurrido = Math.max(
        0,
        Math.floor((Date.now() - estado.tiempoInicio) / 1000)
      );
    }
=======
    estado.tiempoTranscurrido = Math.floor(
      (Date.now() - estado.tiempoInicio) / 1000
    );

    actualizarCronometro();
>>>>>>> origin/main
    detenerCronometro();

    // Calcular tiempo y puntuación.

    const mins = Math.floor(
      estado.tiempoTranscurrido / 60
    );

    const segs = estado.tiempoTranscurrido % 60;

    const porcentaje =
      preguntas.length > 0

        ? Math.round(
            (estado.correctas / preguntas.length) * 100
          )

        : 0;

    const set = (id, val) => {

      const el = $(id);

      if (el) el.textContent = val;

    };

    set(
      "resultTime",
      `${pad(mins)}:${pad(segs)}`
    );

    set(
      "resultScore",
      `${estado.correctas}/${preguntas.length}`
    );

    set("resultCorrect", estado.correctas);

    set("resultIncorrect", estado.incorrectas);

    set("resultPercentage", `${porcentaje}%`);

<<<<<<< HEAD
    // Registro ampliado para alimentar las estadísticas del dashboard.
    const registroExamen = {
      finishedAt: Date.now(),
      university: examParams.get("universidad") || "UNAM",
      area: examParams.get("area") || null,
      mode: examParams.get("modo") === "simulacro" ? "simulacro" : "practica",
      correct: estado.correctas,
      incorrect: estado.incorrectas,
      unanswered: preguntas.length - estado.respondidas,
      total: preguntas.length,
      percentage: porcentaje,
      durationSeconds: estado.tiempoTranscurrido,
      topics: resumirRendimientoPorTema()
    };

    if (!saveExamResult(registroExamen)) {
      mostrarToast("El resultado se calculó, pero no se pudo guardar en este navegador.");
=======
    // Registro para el historial académico.

    const registro = {

      finishedAt: Date.now(),

      university: contextoExamen.universidad,

      area: contextoExamen.area,

      mode:
        examParams.get("modo") === "simulacro"
          ? "simulacro"
          : "practica",

      correct: estado.correctas,

      incorrect: estado.incorrectas,

      unanswered:
        preguntas.length - estado.respondidas,

      durationSeconds:
        estado.tiempoTranscurrido,

      total: preguntas.length,

      topics: estado.resultadosIA
        .filter(answer => typeof answer.tema === "string" && answer.tema.trim())
        .map(answer => ({ id: String(answer.id), topic: answer.tema.trim(), correct: answer.correcto }))

    };

    const previous = loadExamHistory();

    renderAnalytics(registro, previous);

    if (!saveExamResult(registro)) {

      mostrarToast(
        "El resultado se calculó, pero no se pudo guardar en este navegador."
      );

>>>>>>> origin/main
    }

    actualizarEstadisticas();

    // Ocultar envío para evitar duplicados.

    ["btnSubmit"].forEach(id => {

      const el = $(id);

      if (el) {
        el.style.display = "none";
      }

    });

    // Mantener navegación para revisar respuestas.

    cargarPregunta();
    generarIndicadores();

    abrirModal("modalResult");

  } catch (err) {

    console.error(
      "Error verificando respuestas:",
      err
    );

    mostrarToast(`Error: ${err.message}`);

    if (btnSubmit) {

      btnSubmit.textContent = "Enviar y Terminar";
      btnSubmit.disabled = false;

    }

  }

}

// ======================================================
// INICIALIZAR EXAMEN
// ======================================================

async function inicializarTest() {

  const params = examParams;

  const universidad =
    params.get("universidad") || "UNAM";

  const area =
    params.get("area") || null;

  const total =
    parseInt(params.get("total") ?? "10", 10);

  const nivel =
    params.get("nivel") || "mixto";

  const modo =
    params.get("modo") || "practica";

  contextoExamen = {
    universidad,
    area
  };

  const titleEl = document.querySelector(".test-title");

  if (titleEl && params.get("universidad")) {

    titleEl.textContent =
      `${modo === "simulacro" ? "Simulacro" : "Test"} — ${universidad}`;

  }

  try {

    // Comprobar conexión con la API.

    await checkHealth().catch(() => {

      throw new Error(

        "No se pudo conectar con la API. Asegúrate de que el servidor FastAPI esté corriendo:\n" +

        "  cd tu-proyecto && uvicorn api:app --reload"

      );

    });

    const examen = await generarExamen({
      universidad,
      area,
      total,
      nivel,
      modo
    });

    preguntas = examen.preguntas;

    // Avisos sobre disponibilidad de preguntas.

    const avisos = [];

    if (
      examen.reglas_aplicadas === false &&
      examen.aviso
    ) {
      avisos.push(examen.aviso);
    }

    if (
      examen.meta &&
      !examen.meta.completo
    ) {

      const faltan = (
        examen.meta.distribucion || []
      )

        .filter(d => d.faltan > 0)

        .map(
          d => `${d.materia} (-${d.faltan})`
        )

        .join(", ");

      avisos.push(

        `Examen incompleto: ${examen.meta.total_entregado} de ${examen.meta.total_pedido} preguntas. Faltan: ${faltan}.`

      );

    }

    if (avisos.length && titleEl) {
      const aviso = document.createElement("div");
      aviso.className = "test-aviso";
      aviso.textContent = avisos.join(" ");
      titleEl.after(aviso);
    }

    if (!preguntas || preguntas.length === 0) {

      throw new Error(

        `No hay preguntas disponibles para ${universidad}${area ? " – " + area : ""}`

      );

    }

    // Preparar estado del examen.

    estado.respuestas =
      new Array(preguntas.length).fill(null);

    estado.preguntaActual = 0;
    estado.respondidas = 0;
    estado.correctas = 0;
    estado.incorrectas = 0;
    estado.testCompletado = false;
    estado.tiempoTranscurrido = 0;

    actualizarEstadisticas();

    const remEl = $("remaining");

    if (remEl) {
      remEl.textContent = preguntas.length;
    }

    cargarPregunta();
    generarIndicadores();
    iniciarCronometro();

    $("btnSubmit").disabled = false;

  } catch (err) {

    console.error(
      "Error inicializando test:",
      err
    );

    const main = document.querySelector(".test-main");

    if (main) {

      main.innerHTML = `

        <div class="test-load-error" role="alert">
          <svg width="64" height="64" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <circle cx="12" cy="12" r="10"/>
            <line x1="12" y1="8" x2="12" y2="12"/>
            <line x1="12" y1="16" x2="12.01" y2="16"/>
          </svg>
          <h2>Error al cargar el examen</h2>
          <p id="examErrorMessage"></p>
          <a class="btn-primary" href="${returnPage}">${returnLabel}</a>
        </div>
      `;

      $("examErrorMessage").textContent = err.message;

    }

  }

}

// ======================================================
// EVENTOS PRINCIPALES
// ======================================================


document.addEventListener("DOMContentLoaded", () => {

  const grid = document.querySelector(".analytics-grid");
  const cards = [...grid.children];

  if (cards.length === 4) {

    for (const indices of [[0, 2], [1, 3]]) {

      const col = element("div", "analytics-column");

      indices.forEach(i => col.append(cards[i]));

      grid.append(col);

    }

  }


  inicializarTest();

  // Modo claro y oscuro.

  const themeButton = $("themeToggle");

  const updateThemeLabel = () => {

    themeButton.textContent =
      document.documentElement.dataset.theme === "dark"

        ? "Modo claro"

        : "Modo oscuro";

  };

  updateThemeLabel();

  themeButton.addEventListener("click", () => {

    const theme =
      document.documentElement.dataset.theme === "dark"
        ? "light"
        : "dark";

    document.documentElement.dataset.theme = theme;

    try {

      localStorage.setItem("lumina-theme", theme);

    } catch (_) {}

    updateThemeLabel();

  });

  // Pregunta anterior.

  $("btnPrev")?.addEventListener("click", () => {

    if (estado.preguntaActual > 0) {

      estado.preguntaActual--;
      cargarPregunta();

    }

  });

  // Pregunta siguiente.

  $("btnNext")?.addEventListener("click", () => {

    if (
      estado.preguntaActual < preguntas.length - 1
    ) {

      estado.preguntaActual++;
      cargarPregunta();

    }

  });

  // Enviar examen.

  $("btnSubmit")?.addEventListener(
    "click",
    async () => {

      const pendientes =
        preguntas.length - estado.respondidas;

      if (pendientes > 0) {

        if (

          !await confirmExamSubmit(pendientes)

        ) {
          return;
        }

      }

      await completarTest();

    }
  );

  // Salir del examen.

  $("btnExit")?.addEventListener("click", () => {

    abrirModal("modalExitConfirm");

  });

  $("btnConfirmCancel")?.addEventListener(
    "click",
    () => {

      cerrarModal("modalExitConfirm");

    }
  );

  // Revisar respuestas.

  $("btnReview")?.addEventListener("click", () => {

    cerrarModal("modalResult");

    estado.preguntaActual = 0;

    cargarPregunta();

    $("btnNext")?.focus();

  });

  $("btnConfirmExit")?.addEventListener(
    "click",
    () => {

      detenerCronometro();

      window.location.href = returnPage;

    }
  );

  // Botones de resultados.

  $("btnBackDashboard").textContent = returnLabel;

  $("btnRetry")?.addEventListener("click", () => {

    location.reload();

  });

  $("btnBackDashboard")?.addEventListener(
    "click",
    () => {

      window.location.href = returnPage;

    }
  );

  // Cerrar confirmación al presionar fuera.

  $("modalExitConfirm")?.addEventListener(
    "click",
    e => {

      if (e.target === e.currentTarget) {

        cerrarModal("modalExitConfirm");

      }

    }
  );

  // Atajos de teclado.

  document.addEventListener("keydown", e => {

    if (
      document.querySelector(".modal.active") ||
      !preguntas.length
    ) {
      return;
    }

    if (
      e.key === "ArrowLeft" &&
      estado.preguntaActual > 0
    ) {

      estado.preguntaActual--;

      cargarPregunta();

    } else if (

      e.key === "ArrowRight" &&
      estado.preguntaActual < preguntas.length - 1

    ) {

      estado.preguntaActual++;

      cargarPregunta();

    } else if (
      e.key >= "1" &&
      e.key <= "4"
    ) {

      seleccionarRespuesta(
        parseInt(e.key, 10) - 1
      );

    }

  });
<<<<<<< HEAD
});
=======

});
>>>>>>> origin/main
