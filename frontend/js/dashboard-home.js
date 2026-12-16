import { loadExamHistory } from "./exam-history.js";

const id = name => document.getElementById(name);
const dayKey = date => [
  date.getFullYear(),
  String(date.getMonth() + 1).padStart(2, "0"),
  String(date.getDate()).padStart(2, "0")
].join("-");

const shortDate = new Intl.DateTimeFormat("es-MX", { day: "numeric", month: "short" });
const fullDate = new Intl.DateTimeFormat("es-MX", { dateStyle: "long" });
const monthFormat = new Intl.DateTimeFormat("es-MX", { month: "long", year: "numeric" });
const weekdayFormat = new Intl.DateTimeFormat("es-MX", { weekday: "short" });

function getCounts(result) {
  const total = Math.max(0, Number(result?.total) || 0);
  const correct = Math.min(total, Math.max(0, Number(result?.correct) || 0));
  const hasUnanswered = Number.isFinite(Number(result?.unanswered));
  const hasIncorrect = Number.isFinite(Number(result?.incorrect));
  const unanswered = hasUnanswered
    ? Math.min(total - correct, Math.max(0, Number(result.unanswered) || 0))
    : 0;
  const incorrect = hasIncorrect
    ? Math.min(total - correct - unanswered, Math.max(0, Number(result.incorrect) || 0))
    : Math.max(0, total - correct - unanswered);

  return { total, correct, incorrect, unanswered };
}

function scoreOf(result) {
  const counts = getCounts(result);
  return counts.total ? counts.correct / counts.total * 100 : 0;
}

function averageOf(results) {
  const totals = results.reduce((sum, result) => {
    const counts = getCounts(result);
    sum.correct += counts.correct;
    sum.total += counts.total;
    return sum;
  }, { correct: 0, total: 0 });

  return totals.total ? Math.round(totals.correct / totals.total * 100) : 0;
}

function chartElement(name, attributes = {}, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  if (text !== "") node.textContent = text;
  return node;
}

function createElement(tag, className, text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== "") node.textContent = text;
  return node;
}

function ensureExtraStatCards() {
  const stats = document.querySelector(".home-stats");
  if (!stats) return;

  const cards = [
    { key: "inicioAciertos", label: "Respuestas correctas" },
    { key: "inicioErrores", label: "Respuestas incorrectas" },
    { key: "inicioSinResponder", label: "Sin responder" }
  ];

  cards.forEach(({ key, label }) => {
    if (id(key)) return;
    const panel = createElement("div", "panel home-stat-extra");
    const term = createElement("dt", "", label);
    const value = createElement("dd", "", "—");
    value.id = key;
    panel.append(term, value);
    stats.append(panel);
  });
}

function ensureAnalyticsPanels() {
  if (id("inicioInsights")) return;

  const stats = document.querySelector(".home-stats");
  if (!stats) return;

  const wrapper = createElement("div", "home-insights-grid");
  wrapper.id = "inicioInsights";

  const answersPanel = createElement("section", "panel home-answers-panel");
  answersPanel.setAttribute("aria-labelledby", "inicioAnswersTitle");
  const answersHeader = createElement("div", "panel-header");
  const answersTitle = createElement("h2", "", "Distribución de respuestas");
  answersTitle.id = "inicioAnswersTitle";
  answersHeader.append(answersTitle);

  const answersContent = createElement("div", "home-answer-content");
  const donut = createElement("div", "home-donut");
  donut.id = "inicioDonut";
  donut.setAttribute("role", "img");
  donut.setAttribute("aria-label", "Distribución de respuestas del estudiante");
  const donutCenter = createElement("div", "home-donut-center");
  const donutTotal = createElement("strong", "", "0");
  donutTotal.id = "inicioTotalPreguntas";
  const donutCaption = createElement("span", "", "preguntas");
  donutCenter.append(donutTotal, donutCaption);
  donut.append(donutCenter);

  const legend = createElement("div", "home-answer-legend");
  legend.id = "inicioRespuestasLeyenda";
  answersContent.append(donut, legend);
  const answersEmpty = createElement("p", "home-note home-analysis-empty", "Completa un examen para consultar la distribución de tus respuestas.");
  answersEmpty.id = "inicioRespuestasVacias";

  answersPanel.append(answersHeader, answersContent, answersEmpty);

  const topicsPanel = createElement("section", "panel home-topics-panel");
  topicsPanel.setAttribute("aria-labelledby", "inicioTopicsTitle");
  const topicsHeader = createElement("div", "panel-header");
  const topicsTitle = createElement("h2", "", "Rendimiento por tema");
  topicsTitle.id = "inicioTopicsTitle";
  topicsHeader.append(topicsTitle);
  const topicsList = createElement("div", "home-topic-performance");
  topicsList.id = "inicioRendimientoTemas";
  const topicsEmpty = createElement("p", "home-note home-analysis-empty", "Todavía no hay resultados de temas disponibles.");
  topicsEmpty.id = "inicioTemasVacios";
  topicsPanel.append(topicsHeader, topicsList, topicsEmpty);

  wrapper.append(answersPanel, topicsPanel);
  stats.insertAdjacentElement("afterend", wrapper);
}

function aggregateAnswers(history) {
  return history.reduce((sum, result) => {
    const counts = getCounts(result);
    sum.total += counts.total;
    sum.correct += counts.correct;
    sum.incorrect += counts.incorrect;
    sum.unanswered += counts.unanswered;
    return sum;
  }, { total: 0, correct: 0, incorrect: 0, unanswered: 0 });
}

function renderAnswerDistribution(history) {
  const totals = aggregateAnswers(history);
  const donut = id("inicioDonut");
  const legend = id("inicioRespuestasLeyenda");
  const empty = id("inicioRespuestasVacias");
  const content = document.querySelector(".home-answer-content");
  if (!donut || !legend || !empty || !content) return;

  const hasResults = totals.total > 0;
  content.hidden = !hasResults;
  empty.hidden = hasResults;
  id("inicioTotalPreguntas").textContent = totals.total;

  if (!hasResults) {
    donut.style.background = "var(--color-lavanda-gris)";
    legend.replaceChildren();
    return;
  }

  const correctEnd = totals.correct / totals.total * 100;
  const incorrectEnd = correctEnd + totals.incorrect / totals.total * 100;
  donut.style.background = `conic-gradient(
    var(--color-azul-tinta) 0% ${correctEnd}%,
    var(--color-error, #c66a78) ${correctEnd}% ${incorrectEnd}%,
    var(--color-lavanda-gris) ${incorrectEnd}% 100%
  )`;

  legend.replaceChildren();
  const items = [
    { label: "Correctas", value: totals.correct, className: "is-correct" },
    { label: "Incorrectas", value: totals.incorrect, className: "is-incorrect" },
    { label: "Sin responder", value: totals.unanswered, className: "is-unanswered" }
  ];

  items.forEach(item => {
    const row = createElement("div", "home-legend-item");
    const labelWrap = createElement("span", "home-legend-label");
    const swatch = createElement("span", `home-legend-swatch ${item.className}`);
    swatch.setAttribute("aria-hidden", "true");
    const label = createElement("span", "", item.label);
    labelWrap.append(swatch, label);
    const value = createElement("strong", "", String(item.value));
    row.append(labelWrap, value);
    legend.append(row);
  });
}

function aggregateTopics(history) {
  const grouped = new Map();

  history.forEach(result => {
    if (!Array.isArray(result.topics)) return;

    result.topics.forEach(topic => {
      const name = String(topic?.name || "Sin tema").trim() || "Sin tema";
      const key = name.toLocaleLowerCase("es-MX");
      const total = Math.max(0, Number(topic?.total) || 0);
      const correct = Math.min(total, Math.max(0, Number(topic?.correct) || 0));
      const unanswered = Math.min(
        total - correct,
        Math.max(0, Number(topic?.unanswered) || 0)
      );
      const incorrect = Number.isFinite(Number(topic?.incorrect))
        ? Math.min(total - correct - unanswered, Math.max(0, Number(topic.incorrect) || 0))
        : Math.max(0, total - correct - unanswered);

      if (!grouped.has(key)) {
        grouped.set(key, { name, total: 0, correct: 0, incorrect: 0, unanswered: 0 });
      }

      const item = grouped.get(key);
      item.total += total;
      item.correct += correct;
      item.incorrect += incorrect;
      item.unanswered += unanswered;
    });
  });

  return Array.from(grouped.values())
    .map(item => ({
      ...item,
      percentage: item.total ? Math.round(item.correct / item.total * 100) : 0
    }))
    .filter(item => item.total > 0)
    .sort((a, b) => a.percentage - b.percentage || b.total - a.total);
}

function renderTopicPerformance(history) {
  const list = id("inicioRendimientoTemas");
  const empty = id("inicioTemasVacios");
  if (!list || !empty) return;

  const topics = aggregateTopics(history);
  list.replaceChildren();
  empty.hidden = topics.length > 0;
  list.hidden = topics.length === 0;

  topics.forEach(topic => {
    const row = createElement("div", "home-topic-row");
    const header = createElement("div", "home-topic-header");
    const name = createElement("span", "home-topic-name", topic.name);
    const score = createElement("strong", "home-topic-score", `${topic.percentage}%`);
    header.append(name, score);

    const track = createElement("div", "home-topic-track");
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", "100");
    track.setAttribute("aria-valuenow", String(topic.percentage));
    track.setAttribute("aria-label", `${topic.name}: ${topic.percentage}% de respuestas correctas`);
    const bar = createElement("div", "home-topic-bar");
    bar.style.width = `${topic.percentage}%`;
    if (topic.percentage < 60) bar.classList.add("needs-reinforcement");
    else if (topic.percentage >= 80) bar.classList.add("high-performance");
    track.append(bar);

    const detail = createElement(
      "p",
      "home-topic-detail",
      `${topic.correct} correctas · ${topic.incorrect} incorrectas · ${topic.total} preguntas`
    );

    row.append(header, track, detail);
    list.append(row);
  });
}

function renderChart(history) {
  const today = new Date();
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(today);
    date.setDate(date.getDate() - 6 + index);
    const key = dayKey(date);
    const results = history.filter(item => dayKey(new Date(item.finishedAt)) === key);
    return { label: weekdayFormat.format(date), date, score: results.length ? averageOf(results) : null };
  });

  const populated = days.some(day => day.score !== null);
  id("inicioSemanaVacia").hidden = populated;
  id("inicioGrafica").hidden = !populated;
  if (!populated) return;

  const svg = id("inicioGraficaSvg");
  const baseline = 145;
  const xFor = index => 50 + index * 73;
  const yFor = score => baseline - score * 1.18;
  const segments = [];
  let run = [];
  svg.replaceChildren();

  for (const value of [0, 25, 50, 75, 100]) {
    const y = yFor(value);
    svg.append(
      chartElement("line", { x1: 42, y1: y, x2: 508, y2: y, class: "chart-guide" }),
      chartElement("text", { x: 37, y: y + 4, "text-anchor": "end" }, value + "%")
    );
  }

<<<<<<< HEAD
  let segment = [];
  const allPoints = [];
  const drawSegment = () => {
    if (segment.length > 1) {
      svg.append(chartElement("polyline", {
        points: segment.map(point => point.join(",")).join(" "),
        class: "chart-line"
      }));
    }
    allPoints.push(...segment);
    segment = [];
  };

  days.forEach((day, index) => {
    const x = 46 + index * 49;
    svg.append(chartElement("text", { x, y: 140, "text-anchor": "middle" }, day.label));
    if (day.score === null) {
      drawSegment();
      return;
    }
    segment.push([x, 122 - day.score * 1.05]);
  });
  drawSegment();

  allPoints.forEach(([cx, cy]) => {
    svg.append(chartElement("circle", { cx, cy, r: 3.5, class: "chart-point" }));
  });

=======
  days.forEach((day, index) => {
    const x = xFor(index);
    svg.append(chartElement("text", { x, y: 165, "text-anchor": "middle" }, day.label));
    if (day.score === null) {
      run = [];
      return;
    }
    if (!run.length) segments.push(run);
    run.push({ x, y: yFor(day.score), score: day.score });
  });

  for (const points of segments) {
    const first = points[0];
    const last = points[points.length - 1];
    const line = points.map(({ x, y }) => `${x},${y}`).join(" ");
    if (points.length > 1) {
      svg.append(
        chartElement("polygon", { points: `${first.x},${baseline} ${line} ${last.x},${baseline}`, class: "chart-fill" }),
        chartElement("polyline", { points: line, class: "chart-line" })
      );
    }
    for (const { x, y } of points) svg.append(chartElement("circle", { cx: x, cy: y, r: 4, class: "chart-point" }));
  }

  const latestRun = segments[segments.length - 1];
  const latestPoint = latestRun[latestRun.length - 1];
  const labelX = Math.min(latestPoint.x, 492);
  const labelY = latestPoint.y - 24;
  svg.append(
    chartElement("rect", { x: labelX - 21, y: labelY, width: 42, height: 17, rx: 6, class: "chart-label-bg" }),
    chartElement("text", { x: labelX, y: labelY + 12, "text-anchor": "middle", class: "chart-label" }, latestPoint.score + "%")
  );
>>>>>>> origin/main
  id("inicioGraficaDatos").textContent = days
    .filter(day => day.score !== null)
    .map(day => shortDate.format(day.date) + ": " + day.score + "%")
    .join(" · ");
}

<<<<<<< HEAD
function formatDuration(seconds) {
  const value = Math.max(0, Number(seconds) || 0);
  const minutes = Math.floor(value / 60);
  const remaining = value % 60;
  return `${String(minutes).padStart(2, "0")}:${String(remaining).padStart(2, "0")}`;
=======
function topicProgress(history) {
  const topics = new Map();
  const gradedQuestions = new Set();

  for (const result of history) {
    if (!Array.isArray(result.topics)) continue;
    for (const entry of result.topics) {
      if (typeof entry?.id !== "string" || typeof entry.topic !== "string" || typeof entry.correct !== "boolean") continue;
      const name = entry.topic.trim().slice(0, 160);
      if (!name || gradedQuestions.has(entry.id)) continue;

      const key = name.normalize("NFC").toLocaleLowerCase("es-MX");
      const topic = topics.get(key) || { name, correct: 0, total: 0 };
      topic.total++;
      topic.correct += Number(entry.correct);
      topics.set(key, topic);
      gradedQuestions.add(entry.id);
    }
  }
  return [...topics.values()];
>>>>>>> origin/main
}

function renderResults() {
  const history = loadExamHistory().slice().sort((a, b) => b.finishedAt - a.finishedAt);
  const latest = history[0];
<<<<<<< HEAD
  const totals = aggregateAnswers(history);

  ensureExtraStatCards();
  ensureAnalyticsPanels();

  id("inicioPromedio").textContent = latest ? averageOf(history) + "%" : "—";
  id("inicioExamenes").textContent = history.length;
  if (id("inicioAciertos")) id("inicioAciertos").textContent = latest ? totals.correct : "—";
  if (id("inicioErrores")) id("inicioErrores").textContent = latest ? totals.incorrect : "—";
  if (id("inicioSinResponder")) id("inicioSinResponder").textContent = latest ? totals.unanswered : "—";
=======
  const average = latest ? averageOf(history) : null;
  id("inicioPromedio").textContent = average === null ? "—" : average + "%";
  id("inicioAnillo").style.setProperty("--home-score", (average ?? 0) + "%");
  id("inicioSimulacros").textContent = history.filter(result => result.mode === "simulacro").length;

  const topics = topicProgress(history);
  const mastered = topics.filter(topic => topic.total >= 3 && scoreOf(topic) >= 80);
  id("inicioDominios").textContent = topics.length ? mastered.length : "—";
>>>>>>> origin/main

  const list = id("inicioResultados");
  list.replaceChildren();
  for (const result of history.slice(0, 3)) {
<<<<<<< HEAD
    const row = createElement("li", "");
    const detail = createElement("span", "");
    const score = createElement("strong", "badge");
    const mode = result.mode === "simulacro" ? "Simulacro" : "Práctica";
    const date = shortDate.format(result.finishedAt);
    const duration = result.durationSeconds != null
      ? ` · ${formatDuration(result.durationSeconds)}`
      : "";
    detail.textContent = `${mode} · ${result.university || "Universidad no indicada"} · ${date}${duration}`;
=======
    const row = document.createElement("li");
    const detail = document.createElement("span");
    const score = document.createElement("strong");
    const mode = result.mode === "simulacro" ? "Simulacro de admisión" : "Práctica";
    detail.textContent = mode + " · " + result.university + " · " + shortDate.format(result.finishedAt);
    score.className = "badge";
>>>>>>> origin/main
    score.textContent = Math.round(scoreOf(result)) + "%";
    row.append(detail, score);
    list.append(row);
  }
  list.hidden = !latest;
  id("inicioResultadosVacios").hidden = Boolean(latest);

<<<<<<< HEAD
  const reinforce = latest && latest.correct < latest.total;
  const weakestTopic = aggregateTopics(history)[0];
  id("inicioSugerencia").textContent = reinforce
    ? weakestTopic
      ? `Conviene reforzar ${weakestTopic.name} (${weakestTopic.percentage}% de aciertos).`
      : "Refuerza lo aprendido con una práctica de dificultad básica."
    : latest ? "Continúa con otra práctica para mantener tu progreso." : "Completa tu primera práctica.";
  id("inicioAccion").href = reinforce ? "#tema-a-mejorar" : "#practicar";
  id("inicioAccion").textContent = reinforce ? "Ver práctica de refuerzo" : "Ver práctica";

=======
  const weakest = topics
    .filter(topic => scoreOf(topic) < 80)
    .sort((a, b) => scoreOf(a) - scoreOf(b) || b.total - a.total)[0];
  const action = id("inicioAccion");
  const label = id("inicioSugerencia");
  if (weakest) {
    action.href = "tutor.html?" + new URLSearchParams({ tema: weakest.name });
    label.textContent = "Repasar " + weakest.name;
  } else {
    const reinforce = latest && latest.correct < latest.total;
    action.href = reinforce ? "#tema-a-mejorar" : "#practicar";
    label.textContent = reinforce ? "Iniciar práctica de refuerzo" : "Iniciar práctica";
  }
>>>>>>> origin/main
  renderChart(history);
  renderAnswerDistribution(history);
  renderTopicPerformance(history);
}

let calendarMonth = new Date();
calendarMonth.setDate(1);

function scheduledDate() {
  try {
    const user = localStorage.getItem("userId");
    const plan = user ? JSON.parse(localStorage.getItem("lumina:study-plan:" + user) || "null") : null;
    return /^\d{4}-\d{2}-\d{2}$/.test(plan?.date) ? plan.date : "";
  } catch {
    return "";
  }
}

function renderCalendar() {
  const calendar = id("inicioCalendario");
  const monthLabel = id("inicioMes");
  if (!calendar || !monthLabel) return;

  const date = scheduledDate();
  const today = dayKey(new Date());
  const year = calendarMonth.getFullYear();
  const month = calendarMonth.getMonth();
  const firstColumn = (calendarMonth.getDay() + 6) % 7;
  const days = new Date(year, month + 1, 0).getDate();
  monthLabel.textContent = monthFormat.format(calendarMonth);
  calendar.replaceChildren();

  for (let start = 0; start < firstColumn + days; start += 7) {
    const row = document.createElement("tr");
    for (let column = 0; column < 7; column++) {
      const day = start + column - firstColumn + 1;
      const cell = document.createElement("td");
      if (day >= 1 && day <= days) {
        const cellDate = new Date(year, month, day);
        const key = dayKey(cellDate);
        cell.textContent = day;
        if (key === today) cell.setAttribute("aria-current", "date");
        if (key === date) {
          cell.className = "session-day";
          cell.setAttribute("aria-label", fullDate.format(cellDate) + ", sesión programada");
        }
      }
      row.append(cell);
    }
    calendar.append(row);
  }

  const nextSession = date ? new Date(date + "T00:00:00") : null;
  id("inicioFecha").textContent = nextSession && Number.isFinite(+nextSession)
    ? "Próxima sesión: " + fullDate.format(nextSession)
    : "Programa tu próxima sesión en Mi aprendizaje.";
}

function changeMonth(offset) {
  calendarMonth = new Date(calendarMonth.getFullYear(), calendarMonth.getMonth() + offset, 1);
  renderCalendar();
}

id("inicioMesAnterior")?.addEventListener("click", () => changeMonth(-1));
id("inicioMesSiguiente")?.addEventListener("click", () => changeMonth(1));

<<<<<<< HEAD
const topics = id("temaList");
function updateTopics() {
  if (!topics) return;
  const count = topics.querySelectorAll(".tema-item").length;
  if (id("inicioTemas")) id("inicioTemas").textContent = count || "—";
}

if (topics) {
  new MutationObserver(updateTopics).observe(topics, { childList: true, subtree: true });
  updateTopics();
}
=======
id("inicioAccion").addEventListener("click", event => {
  const target = event.currentTarget.getAttribute("href");
  if (!target.startsWith("#")) return;
  event.preventDefault();
  id(target.slice(1)).click();
});
>>>>>>> origin/main

function refresh() {
  renderResults();
  renderCalendar();
}

refresh();
window.addEventListener("pageshow", refresh);
window.addEventListener("storage", refresh);