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
const scoreOf = result => result.correct / result.total * 100;
const averageOf = results => Math.round(results.reduce((sum, result) => sum + scoreOf(result), 0) / results.length);

function chartElement(name, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  if (text) node.textContent = text;
  return node;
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
  id("inicioGraficaDatos").textContent = days
    .filter(day => day.score !== null)
    .map(day => shortDate.format(day.date) + ": " + day.score + "%")
    .join(" · ");
}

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
}

function renderResults() {
  const history = loadExamHistory().sort((a, b) => b.finishedAt - a.finishedAt);
  const latest = history[0];
  const average = latest ? averageOf(history) : null;
  id("inicioPromedio").textContent = average === null ? "—" : average + "%";
  id("inicioAnillo").style.setProperty("--home-score", (average ?? 0) + "%");
  id("inicioSimulacros").textContent = history.filter(result => result.mode === "simulacro").length;

  const topics = topicProgress(history);
  const mastered = topics.filter(topic => topic.total >= 3 && scoreOf(topic) >= 80);
  id("inicioDominios").textContent = topics.length ? mastered.length : "—";

  const list = id("inicioResultados");
  list.replaceChildren();
  for (const result of history.slice(0, 3)) {
    const row = document.createElement("li");
    const detail = document.createElement("span");
    const score = document.createElement("strong");
    const mode = result.mode === "simulacro" ? "Simulacro de admisión" : "Práctica";
    detail.textContent = mode + " · " + result.university + " · " + shortDate.format(result.finishedAt);
    score.className = "badge";
    score.textContent = Math.round(scoreOf(result)) + "%";
    row.append(detail, score);
    list.append(row);
  }
  list.hidden = !latest;
  id("inicioResultadosVacios").hidden = Boolean(latest);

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
  renderChart(history);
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
  const date = scheduledDate();
  const today = dayKey(new Date());
  const year = calendarMonth.getFullYear();
  const month = calendarMonth.getMonth();
  const firstColumn = (calendarMonth.getDay() + 6) % 7;
  const days = new Date(year, month + 1, 0).getDate();
  const calendar = id("inicioCalendario");
  id("inicioMes").textContent = monthFormat.format(calendarMonth);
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

  const nextSession = new Date(date + "T00:00:00");
  id("inicioFecha").textContent = date && Number.isFinite(+nextSession)
    ? "Próxima sesión: " + fullDate.format(nextSession)
    : "Programa tu próxima sesión en Mi aprendizaje.";
}

function changeMonth(offset) {
  calendarMonth = new Date(calendarMonth.getFullYear(), calendarMonth.getMonth() + offset, 1);
  renderCalendar();
}

id("inicioMesAnterior").addEventListener("click", () => changeMonth(-1));
id("inicioMesSiguiente").addEventListener("click", () => changeMonth(1));

id("inicioAccion").addEventListener("click", event => {
  const target = event.currentTarget.getAttribute("href");
  if (!target.startsWith("#")) return;
  event.preventDefault();
  id(target.slice(1)).click();
});

function refresh() {
  renderResults();
  renderCalendar();
}
refresh();
window.addEventListener("pageshow", refresh);
window.addEventListener("storage", refresh);
