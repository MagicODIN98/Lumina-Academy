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
  svg.replaceChildren();
  for (const value of [0, 25, 50, 75, 100]) {
    const y = 122 - value * 1.05;
    svg.append(
      chartElement("line", { x1: 40, y1: y, x2: 348, y2: y, class: "chart-guide" }),
      chartElement("text", { x: 34, y: y + 3, "text-anchor": "end" }, value + "%")
    );
  }

  const points = days.flatMap((day, index) => {
    const x = 46 + index * 49;
    svg.append(chartElement("text", { x, y: 140, "text-anchor": "middle" }, day.label));
    return day.score === null ? [] : [[x, 122 - day.score * 1.05]];
  });
  svg.append(chartElement("polyline", { points: points.map(point => point.join(",")).join(" "), class: "chart-line" }));
  for (const [cx, cy] of points) {
    svg.append(chartElement("circle", { cx, cy, r: 3.5, class: "chart-point" }));
  }
  id("inicioGraficaDatos").textContent = days
    .filter(day => day.score !== null)
    .map(day => shortDate.format(day.date) + ": " + day.score + "%")
    .join(" · ");
}

function renderResults() {
  const history = loadExamHistory().sort((a, b) => b.finishedAt - a.finishedAt);
  const latest = history[0];
  id("inicioPromedio").textContent = latest ? averageOf(history) + "%" : "—";
  id("inicioExamenes").textContent = history.length;

  const list = id("inicioResultados");
  list.replaceChildren();
  for (const result of history.slice(0, 3)) {
    const row = document.createElement("li");
    const detail = document.createElement("span");
    const score = document.createElement("strong");
    detail.textContent = "Práctica · " + result.university + " · " + shortDate.format(result.finishedAt);
    score.className = "badge";
    score.textContent = Math.round(scoreOf(result)) + "%";
    row.append(detail, score);
    list.append(row);
  }
  list.hidden = !latest;
  id("inicioResultadosVacios").hidden = Boolean(latest);

  const reinforce = latest && latest.correct < latest.total;
  id("inicioSugerencia").textContent = reinforce
    ? "Refuerza lo aprendido con una práctica de dificultad básica."
    : latest ? "Continúa con otra práctica." : "Completa tu primera práctica.";
  id("inicioAccion").href = reinforce ? "#tema-a-mejorar" : "#practicar";
  id("inicioAccion").textContent = reinforce ? "Ver práctica de refuerzo" : "Ver práctica";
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

const topics = id("temaList");
function updateTopics() {
  const count = topics.querySelectorAll(".tema-item").length;
  id("inicioTemas").textContent = count || "—";
}
new MutationObserver(updateTopics).observe(topics, { childList: true });
updateTopics();

for (const card of document.querySelectorAll('.main-grid [role="button"]')) {
  card.addEventListener("keydown", event => {
    if (event.key === " ") {
      event.preventDefault();
      card.click();
    }
  });
}

function refresh() {
  renderResults();
  renderCalendar();
}
refresh();
window.addEventListener("pageshow", refresh);
window.addEventListener("storage", refresh);
