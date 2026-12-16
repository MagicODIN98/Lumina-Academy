
/* ======================================================
   LUMINA ACADEMY
   Mi aprendizaje — Versión 2.1
   Estadísticas acumuladas e historial compatible
   ====================================================== */

import { loadExamHistory } from "./exam-history.js";
import { renderTrend } from "./performance-ui.js";

// ======================================================
// UTILIDADES
// ======================================================

const el = (tag, text, cls) => {
  const node = document.createElement(tag);

  if (text != null) {
    node.textContent = text;
  }

  if (cls) {
    node.className = cls;
  }

  return node;
};

const valid = n =>
  Number.isInteger(n) && n >= 0;

const stats =
  document.querySelector(".learning-stats");

const main =
  document.querySelector(".learning-page");

// ======================================================
// PANEL DE ANÁLISIS ACUMULADO
// ======================================================

const panel = el("section", null, "panel");

panel.id = "learningAnalytics";

const title = el("h3", "Análisis acumulado");

const chart = el("div");

chart.style.color = "var(--color-azul-tinta)";

const note = el("p", null, "learning-note");

const details = el("div");

panel.append(title, chart, note, details);

const planPanel = document.querySelector(
  '[aria-labelledby="planTitulo"]'
);

main.insertBefore(
  panel,
  planPanel?.parentNode === main
    ? planPanel
    : null
);

// ======================================================
// TARJETAS DE INDICADORES
// ======================================================

function addStat(id, label) {

  const card = el("div", null, "learning-stat");

  const heading = el("dt", label);

  const value = el("dd", "—");
  value.id = id;

  const coverage = el("small");

  coverage.id = `${id}Coverage`;

  Object.assign(coverage.style, {
    display: "block",
    fontSize: ".72rem",
    fontWeight: "400",
    lineHeight: "1.5",
    marginTop: ".5rem",
    opacity: ".8"
  });

  card.append(heading, value, coverage);

  stats.append(card);

}

addStat("totalCorrect", "Aciertos acumulados");
addStat("totalWrong", "Errores acumulados");
addStat("totalSkipped", "Sin responder");
addStat("totalTime", "Tiempo de práctica");

// ======================================================
// FORMATO DEL TIEMPO
// ======================================================

function duration(seconds) {

  const hours = Math.floor(seconds / 3600);

  const minutes = Math.floor(
    (seconds % 3600) / 60
  );

  const secs = seconds % 60;

  if (hours > 0) {
    return `${hours} h ${minutes} min`;
  }

  return `${minutes} min ${secs} s`;

}

// ======================================================
// RECUPERAR DATOS DISPONIBLES
// ======================================================

function summarize(history, key) {

  const available = history.filter(
    item => valid(item[key])
  );

  return {

    value: available.reduce(
      (sum, item) => sum + item[key],
      0
    ),

    count: available.length,

    total: history.length

  };

}

// ======================================================
// MOSTRAR INDICADORES
// ======================================================

function renderStat(
  id,
  summary,
  formatter = value => String(value)
) {

  const value = document.getElementById(id);

  const coverage = document.getElementById(
    `${id}Coverage`
  );

  if (!value || !coverage) return;

  if (summary.total === 0) {

    value.textContent = formatter(0);

    coverage.textContent =
      "Aún no hay exámenes.";

    return;

  }

  if (summary.count === 0) {

    value.textContent = "—";

    coverage.textContent =
      "Sin registros disponibles.";

    return;

  }

  value.textContent = formatter(summary.value);

  if (summary.count < summary.total) {

    coverage.textContent =
      `Total parcial · ${summary.count} de ` +
      `${summary.total} exámenes.`;

  } else {

    coverage.textContent =
      `${summary.total} ${
        summary.total === 1
          ? "examen registrado"
          : "exámenes registrados"
      }.`;

  }

}

// ======================================================
// ESTADÍSTICAS ACADÉMICAS
// ======================================================

function aggregate(history, key) {

  const groups = new Map();

  for (const attempt of history) {

    const entries = attempt.breakdown?.[key];

    if (!Array.isArray(entries)) continue;

    for (const group of entries) {

      if (
        typeof group.name !== "string" ||
        !group.name.trim() ||
        !valid(group.total) ||
        group.total === 0 ||
        !valid(group.correct) ||
        group.correct > group.total
      ) {
        continue;
      }

      const name = group.name.trim();

      const normalized =
        name.toLocaleLowerCase("es");

      const current = groups.get(normalized) || {
        name,
        total: 0,
        correct: 0
      };

      current.total += group.total;
      current.correct += group.correct;

      groups.set(normalized, current);

    }

  }

  return [...groups.values()];

}

// ======================================================
// RENDERIZAR BARRAS DE RENDIMIENTO
// ======================================================

function renderGroups(
  host,
  heading,
  groups,
  weakOnly = false
) {

  host.append(el("h4", heading));

  const items = groups

    .filter(
      group =>
        !weakOnly ||
        group.correct / group.total < .6
    )

    .sort(
      (a, b) =>
        a.correct / a.total -
        b.correct / b.total
    );

  if (!items.length) {

    const message = groups.length

      ? "No hay temas por debajo del 60 %."

      : "Completa más exámenes para obtener estadísticas.";

    host.append(
      el("p", message, "learning-note")
    );

    return;

  }

  const list = el(
    "ul",
    null,
    "learning-history"
  );

  for (const group of items) {

    const row = el("li");

    const percentage = Math.round(
      group.correct / group.total * 100
    );

    const label = el(
      "span",
      `${group.name} (${group.correct}/${group.total})`
    );

    const score = el(
      "strong",
      `${percentage}%`
    );

    const bar = el("progress");

    bar.max = 100;
    bar.value = percentage;

    bar.setAttribute(
      "aria-label",
      `${group.name}: ${percentage}%`
    );

    row.append(label, score, bar);

    list.append(row);

  }

  host.append(list);

}

// ======================================================
// RECOMENDACIONES PERSONALIZADAS
// ======================================================

function renderRecommendations(host, topics) {

  const weak = topics

    .filter(
      group =>
        group.correct / group.total < .6
    )

    .sort(
      (a, b) =>
        a.correct / a.total -
        b.correct / b.total
    )

    .slice(0, 3);

  host.append(
    el("h4", "Recomendaciones de estudio")
  );

  if (!topics.length) {

    host.append(
      el(
        "p",
        "Realiza una práctica para identificar tus áreas de mejora.",
        "learning-note"
      )
    );

    return;

  }

  if (!weak.length) {

    host.append(
      el(
        "p",
        "Continúa practicando para consolidar tus conocimientos.",
        "learning-note"
      )
    );

    return;

  }

  const list = el("ul");

  for (const topic of weak) {

    const percentage = Math.round(
      topic.correct / topic.total * 100
    );

    const item = el(
      "li",
      `Refuerza ${topic.name}. ` +
      `Tu rendimiento registrado es del ${percentage}%.`
    );

    item.style.marginBottom = ".65rem";

    list.append(item);

  }

  host.append(list);

  host.append(
    el(
      "p",
      "Estas recomendaciones se basan en las preguntas registradas. " +
      "Un tema con pocas preguntas requiere más práctica " +
      "antes de evaluar tu dominio.",
      "learning-note"
    )
  );

}

// ======================================================
// RENDERIZAR PANEL PRINCIPAL
// ======================================================

function render() {

  const history = loadExamHistory().sort(
    (a, b) => a.finishedAt - b.finishedAt
  );

  // Indicadores acumulados.

  renderStat(
    "totalCorrect",
    summarize(history, "correct")
  );

  renderStat(
    "totalWrong",
    summarize(history, "incorrect")
  );

  renderStat(
    "totalSkipped",
    summarize(history, "unanswered")
  );

  renderStat(
    "totalTime",
    summarize(history, "durationSeconds"),
    duration
  );

  // Evolución académica.

  renderTrend(
    chart,
    history.slice(-7)
  );

  // Identificar registros detallados.

  const available = history.filter(
    item =>
      Array.isArray(
        item.breakdown?.subjects
      )
  );

  note.textContent =

    `Detalle académico disponible en ` +
    `${available.length} de ${history.length} exámenes. ` +

    "La gráfica muestra hasta los últimos siete intentos. " +

    "Los exámenes pueden variar en universidad, " +
    "área y dificultad.";

  details.replaceChildren();

  // Agrupar datos académicos.

  const subjects = aggregate(
    history,
    "subjects"
  );

  const difficulty = aggregate(
    history,
    "difficulty"
  );

  const topics = aggregate(
    history,
    "topics"
  );

  // Rendimiento por materia.

  renderGroups(
    details,
    "Rendimiento por materia",
    subjects
  );

  // Rendimiento por dificultad.

  renderGroups(
    details,
    "Rendimiento por dificultad",
    difficulty
  );

  // Temas débiles.

  renderGroups(
    details,
    "Temas a reforzar",
    topics,
    true
  );

  // Recomendaciones académicas.

  renderRecommendations(
    details,
    topics
  );

}

// ======================================================
// INICIALIZACIÓN
// ======================================================

render();

window.addEventListener(
  "pageshow",
  render
);
