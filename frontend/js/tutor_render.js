// tutor_render.js — Markdown + fórmulas LaTeX para las lecciones y el chat del tutor
//
// El texto lo genera una IA, así que NUNCA se inserta tal cual en la página:
//   1) las fórmulas se apartan antes de interpretar el Markdown (si no, el "_" de x_1 o los
//      "\\" de LaTeX se confunden con cursivas y saltos),
//   2) el Markdown se convierte a HTML y se SANEA con DOMPurify,
//   3) al final se dibujan las fórmulas con KaTeX (que escapa su propio contenido).
// Si las librerías no cargaron (sin internet), se muestra el texto plano escapado.

const RE_BLOQUE   = /\$\$([\s\S]+?)\$\$/g;                 // $$ ... $$
const RE_CORCHETE = /\\\[([\s\S]+?)\\\]/g;                 // \[ ... \]
const RE_PAREN    = /\\\(([\s\S]+?)\\\)/g;                 // \( ... \)
const RE_EN_LINEA = /(?<![\\$])\$([^$\n]+?)\$(?!\$)/g;     // $ ... $ (sin cruzar renglones)

/** "$20 pesos y $30" no es una fórmula: dígitos + espacio + palabra de 2+ letras. */
export function pareceMonedaOProsa(contenido) {
  return /^\s*\d[\d.,]*\s+\p{L}{2,}/u.test(contenido);
}

export function escaparHtml(texto) {
  return String(texto ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function textoPlano(md) {
  return "<p>" + escaparHtml(md).replace(/\n{2,}/g, "</p><p>").replace(/\n/g, "<br>") + "</p>";
}

/**
 * @param {{marked?: object, DOMPurify?: object, katex?: object}} libs
 * @returns {(markdown: string) => string} función que devuelve HTML seguro
 */
export function crearRenderizador({ marked, DOMPurify, katex } = {}) {
  return function renderizar(md) {
    md = String(md ?? "");
    if (!marked || !DOMPurify) return textoPlano(md);

    // 1) apartar las fórmulas
    const piezas = [];
    const guardar = (tex, display) => {
      piezas.push({ tex: tex.trim(), display });
      return `ZQM${piezas.length - 1}QZ`;
    };
    const texto = md
      .replace(RE_BLOQUE,   (_, m) => guardar(m, true))
      .replace(RE_CORCHETE, (_, m) => guardar(m, true))
      .replace(RE_PAREN,    (_, m) => guardar(m, false))
      .replace(RE_EN_LINEA, (todo, m) => (pareceMonedaOProsa(m) ? todo : guardar(m, false)));

    // 2) Markdown → HTML saneado (breaks:true respeta los saltos de línea de las soluciones)
    let html = marked.parse(texto, { gfm: true, breaks: true });
    html = DOMPurify.sanitize(html);

    // 3) devolver las fórmulas ya dibujadas
    return html.replace(/ZQM(\d+)QZ/g, (_, i) => {
      const p = piezas[Number(i)];
      if (!p) return "";
      if (!katex) return `<code>${escaparHtml(p.tex)}</code>`;
      try {
        return katex.renderToString(p.tex, {
          displayMode: p.display, throwOnError: false, strict: "ignore", trust: false,
        });
      } catch (_) {
        return `<code>${escaparHtml(p.tex)}</code>`;
      }
    });
  };
}