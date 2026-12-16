/* Lumina Academy — Componentes de rendimiento */

const NS = "http://www.w3.org/2000/svg";

function svg(tag, attrs, text) {

  const el = document.createElementNS(NS, tag);

  Object.entries(attrs).forEach(([k, v]) => {
    el.setAttribute(k, v);
  });

  if (text != null) {
    el.textContent = text;
  }

  return el;

}

// ======================================================
// GRÁFICA DE EVOLUCIÓN
// ======================================================

export function renderTrend(
  host,
  attempts,
  current = false
) {

  host.replaceChildren();

  if (!attempts.length) {

    host.textContent =
      "Aún no hay exámenes registrados.";

    return;

  }

  const values = attempts.map(
    a => Math.round(100 * a.correct / a.total)
  );

  const chart = svg("svg", {
    viewBox: "0 0 360 204",
    class: "trend-svg",
    role: "img",
    "aria-label":
      "Evolución: " + values.join("%, ") + "%"
  });

  const xs = values.map(
    (_, i) => values.length === 1
      ? 195
      : 48 + 282 * i / (values.length - 1)
  );

  const y = v => 165 - 1.4 * v;

  // Ejes y líneas de referencia.

  for (const tick of [0, 25, 50, 75, 100]) {

    chart.append(

      svg("line", {
        x1: 40,
        x2: 344,
        y1: y(tick),
        y2: y(tick),
        stroke: "currentColor",
        opacity: .17,
        "stroke-dasharray": "4 4"
      }),

      svg("text", {
        x: 34,
        y: y(tick) + 4,
        "text-anchor": "end",
        "font-size": 10,
        fill: "currentColor"
      }, tick + "%")

    );

  }

  // Línea de evolución.

  if (values.length > 1) {

    chart.append(

      svg("polyline", {
        points: values.map(
          (v, i) => `${xs[i]},${y(v)}`
        ).join(" "),
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 2.5,
        "stroke-linejoin": "round"
      })

    );

  }

  // Puntos y porcentajes.

  values.forEach((v, i) => {

    chart.append(

      svg("circle", {
        cx: xs[i],
        cy: y(v),
        r: 4,
        fill: "currentColor"
      }),

      svg("text", {
        x: xs[i],
        y: y(v) - 9,
        "text-anchor": "middle",
        "font-size": 11,
        fill: "currentColor",
        "font-weight": 700
      }, v + "%"),

      svg("text", {
        x: xs[i],
        y: 185,
        "text-anchor": "middle",
        "font-size": 10,
        fill: "currentColor"
      },

        current && i === values.length - 1
          ? "Actual"
          : `#${i + 1}`

      )

    );

  });

  host.append(chart);

}

// ======================================================
// CONFIRMACIÓN PERSONALIZADA
// ======================================================

export function confirmExamSubmit(pending) {

  return new Promise(resolve => {

    const dialog = document.createElement("dialog");

    dialog.className = "exam-confirm";

    dialog.setAttribute(
      "aria-labelledby",
      "confirmSubmitTitle"
    );

    dialog.innerHTML = `

      <form method="dialog">

        <h2 id="confirmSubmitTitle">
          ¿Finalizar el examen?
        </h2>

        <p></p>

        <div class="modal-buttons">

          <button class="btn-secondary"
                  value="cancel"
                  autofocus>
            Seguir respondiendo
          </button>

          <button class="btn-primary"
                  value="send">
            Enviar examen
          </button>

        </div>

      </form>

    `;

    dialog.querySelector("p").textContent =

      `Tienes ${pending} ${
        pending === 1
          ? "pregunta pendiente"
          : "preguntas pendientes"
      }. Se registrarán como no respondidas.`;

    dialog.addEventListener("close", () => {

      const accepted =
        dialog.returnValue === "send";

      dialog.remove();

      resolve(accepted);

    }, { once: true });

    document.body.append(dialog);

    dialog.showModal();

  });

}
