/* ═══════════════════════════════════════════════════════════════════════════
   tutor.js — Modo Tutor
   Ruta de estudio (curso / materia / tema) | Lección | Práctica | Chat
   Carga con type="module" desde pages/tutor.html
═══════════════════════════════════════════════════════════════════════════ */

import {
  tutorProveedores, tutorMaterias, tutorPlan, tutorTemario,
  tutorLeccion, tutorChat, verificarRespuestas,
} from "../js/api_service.js";
import { crearRenderizador, escaparHtml as esc } from "../js/tutor_render.js";

const $ = (id) => document.getElementById(id);
const renderMd = crearRenderizador({
  marked: window.marked, DOMPurify: window.DOMPurify, katex: window.katex,
});

// ── Estado ────────────────────────────────────────────────────────────────
const S = {
  perfil: null,
  proveedores: [],
  ctx: null,            // /tutor/materias
  plan: null,           // /tutor/plan (curso)
  modo: "curso",        // curso | materia | tema
  materiaSel: null,     // pestaña «Una materia»
  abiertas: new Set(),  // materias desplegadas
  abierta: null,        // lección en pantalla { materia, tema, puntos, datos }
  token: 0,             // evita que una respuesta tardía pise a otra lección
  chats: new Map(),     // "materia|tema" → [{rol, texto}]
  chatError: null,      // { clave, mensaje }
  chatOcupado: false,
  ocupado: false,       // preparando temarios
  progreso: new Set(),  // "materia|tema" completados
  explicar: null,       // pregunta fallada que llegó desde el examen
};

const LS_AJUSTES = "tutor_ajustes_v1";
const LS_PROGRESO = "tutor_progreso_v1";

// ── Utilidades ────────────────────────────────────────────────────────────
function el(tag, texto = "", clase = "") {
  const e = document.createElement(tag);
  if (texto) e.textContent = texto;
  if (clase) e.className = clase;
  return e;
}

function toast(msg, ms = 3500) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("visible");
  clearTimeout(t._t);
  t._t = setTimeout(() => t.classList.remove("visible"), ms);
}

function fmtTiempo(seg) {
  const s = Math.floor(seg);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const esAbort = (e) => e && e.name === "AbortError";

function leerPerfil() {
  const p = new URLSearchParams(location.search);
  let u = {};
  try { u = JSON.parse(localStorage.getItem("currentUser") || "{}") || {}; } catch (_) { /* sin sesión local */ }
  return {
    nombre: u.name || "Estudiante",
    universidad: (p.get("universidad") || u.university || "UNAM").trim(),
    area: p.get("area") || u.area || null,
    areaNombre: u.areaName || "",
    uniNombre: u.universityName || "",
  };
}

// ── Ajustes y progreso (localStorage) ─────────────────────────────────────
function cargarAjustes() {
  try { return JSON.parse(localStorage.getItem(LS_AJUSTES) || "{}") || {}; } catch (_) { return {}; }
}
function guardarAjustes() {
  try {
    localStorage.setItem(LS_AJUSTES, JSON.stringify({
      proveedor: $("selProveedor").value, modelo: $("selModelo").value, fuente: $("selFuente").value,
    }));
  } catch (_) { /* almacenamiento lleno o bloqueado */ }
}

const claveProgreso = () => `${S.perfil.universidad}|${S.perfil.area || ""}`;
const claveTema = (materia, tema) => `${materia || ""}|${tema}`;

function cargarProgreso() {
  try {
    const todo = JSON.parse(localStorage.getItem(LS_PROGRESO) || "{}") || {};
    S.progreso = new Set(todo[claveProgreso()] || []);
  } catch (_) { S.progreso = new Set(); }
}
function guardarProgreso() {
  try {
    const todo = JSON.parse(localStorage.getItem(LS_PROGRESO) || "{}") || {};
    todo[claveProgreso()] = [...S.progreso];
    localStorage.setItem(LS_PROGRESO, JSON.stringify(todo));
  } catch (_) { /* ignorar */ }
}
const estaHecho = (materia, tema) => S.progreso.has(claveTema(materia, tema));

// ── IA: proveedores y modelos ─────────────────────────────────────────────
const proveedorActual = () => S.proveedores.find((p) => p.id === $("selProveedor").value) || null;

function ia() {
  const p = proveedorActual();
  const modelo = $("selModelo").value;
  return { proveedor: p ? p.id : "local", ...(modelo ? { modelo } : {}), fuente: $("selFuente").value };
}

function requiereIA() {
  const p = proveedorActual();
  if (!p) {
    toast("No hay conexión con el servidor. ¿Está encendido uvicorn?", 5000);
    return false;
  }
  if (!p.disponible) {
    toast(`La IA «${p.nombre}» no está disponible: ${p.motivo || "revisa la configuración"}`, 6000);
    return false;
  }
  return true;
}

async function cargarProveedores() {
  const estado = $("iaEstado");
  estado.className = "ia-estado";
  estado.textContent = "Detectando IA…";
  try {
    S.proveedores = (await tutorProveedores()).proveedores || [];
  } catch (e) {
    S.proveedores = [];
    $("selProveedor").innerHTML = "";
    $("selModelo").innerHTML = "";
    estado.className = "ia-estado mal";
    estado.textContent = e.message;
    return;
  }
  const guardado = cargarAjustes();
  const sel = $("selProveedor");
  sel.innerHTML = "";
  for (const p of S.proveedores) {
    const o = el("option", p.disponible ? p.nombre : `${p.nombre} (no disponible)`);
    o.value = p.id;
    sel.append(o);
  }
  const preferido = S.proveedores.find((p) => p.id === guardado.proveedor && p.disponible)
    || S.proveedores.find((p) => p.disponible) || S.proveedores[0];
  if (preferido) sel.value = preferido.id;
  poblarModelos(guardado.modelo);
}

function poblarModelos(modeloGuardado) {
  const p = proveedorActual();
  const sel = $("selModelo");
  sel.innerHTML = "";
  if (!p) return;
  const lista = p.modelos && p.modelos.length ? p.modelos : (p.modelo_por_defecto ? [p.modelo_por_defecto] : []);
  for (const m of lista) { const o = el("option", m); o.value = m; sel.append(o); }
  if (modeloGuardado && lista.includes(modeloGuardado)) sel.value = modeloGuardado;
  else if (p.modelo_por_defecto && lista.includes(p.modelo_por_defecto)) sel.value = p.modelo_por_defecto;
  const estado = $("iaEstado");
  estado.className = `ia-estado ${p.disponible ? "ok" : "mal"}`;
  estado.textContent = p.disponible ? "Listo" : (p.motivo || "No disponible");
}

// ── Indicadores de espera ─────────────────────────────────────────────────
const notaEspera = () => {
  const p = proveedorActual();
  return p && p.local
    ? "Con IA local puede tardar varios minutos según tu equipo. Se guarda, así que la próxima vez será inmediata."
    : "Suele tardar unos segundos. Se guarda para la próxima vez.";
};

/** Panel grande de espera dentro del área de contenido. */
function mostrarCarga(contenedor, titulo) {
  const ctl = new AbortController();
  const t0 = Date.now();
  contenedor.innerHTML = `
    <div class="carga">
      <div class="spinner" aria-hidden="true"></div>
      <h3>${esc(titulo)}</h3>
      <div class="reloj">0:00</div>
      <p>${esc(notaEspera())}</p>
      <button class="btn-accion sec" type="button" style="width:auto;padding:.5rem 1rem;margin-top:.8rem">Cancelar</button>
    </div>`;
  const reloj = contenedor.querySelector(".reloj");
  const id = setInterval(() => { reloj.textContent = fmtTiempo((Date.now() - t0) / 1000); }, 500);
  contenedor.querySelector("button").addEventListener("click", () => ctl.abort());
  return { signal: ctl.signal, detener: () => clearInterval(id) };
}

/** Franja de estado en la ruta de estudio (temarios). */
function estadoPlan(texto) {
  const caja = $("planEstado");
  if (!texto) { caja.innerHTML = ""; return null; }
  const ctl = new AbortController();
  const t0 = Date.now();
  caja.innerHTML = `<div class="spinner mini" aria-hidden="true"></div><span></span>
                    <button class="btn-mini" type="button">Cancelar</button>`;
  const span = caja.querySelector("span");
  const pintar = () => { span.textContent = `${texto} ${fmtTiempo((Date.now() - t0) / 1000)}`; };
  pintar();
  const id = setInterval(pintar, 500);
  caja.querySelector("button").addEventListener("click", () => ctl.abort());
  return { signal: ctl.signal, detener: () => clearInterval(id) };
}

// ── Plan de estudio ───────────────────────────────────────────────────────
async function cargarContexto() {
  const { universidad, area } = S.perfil;
  try {
    S.ctx = await tutorMaterias(universidad, area);
    prepararSelectorFuente();
    S.plan = S.ctx.reglas_aplicadas ? await tutorPlan({ universidad, area, modo: "curso", fuente: $("selFuente").value }) : null;
  } catch (e) {
    S.ctx = null;
    S.plan = null;
    toast(e.message, 6000);
  }
  if (S.ctx && !S.materiaSel && S.ctx.materias.length) S.materiaSel = S.ctx.materias[0].materia;
  renderPlan();
}

async function refrescarPlan() {
  const { universidad, area } = S.perfil;
  S.plan = await tutorPlan({ universidad, area, modo: "curso", fuente: $("selFuente").value });
}

/** La opción «Guía oficial» sólo existe si hay una guía cargada para esta universidad y área. */
function prepararSelectorFuente() {
  const sel = $("selFuente");
  const hay = !!(S.ctx && S.ctx.guia);
  const opt = sel.querySelector('option[value="guia"]');
  opt.disabled = !hay;
  opt.textContent = hay ? "Guía oficial" : "Guía oficial (no cargada)";
  if (!hay && sel.value === "guia") sel.value = "auto";
}

async function cambiarFuente() {
  guardarAjustes();
  if (S.ocupado) return;
  try {
    if (S.ctx && S.ctx.reglas_aplicadas) await refrescarPlan();
  } catch (e) {
    toast(e.message, 6000);
    $("selFuente").value = "auto";
    guardarAjustes();
    if (S.ctx && S.ctx.reglas_aplicadas) await refrescarPlan();
  }
  renderPlan();
  toast(`Fuente: ${$("selFuente").selectedOptions[0].textContent}. Abre un tema para verla en acción.`);
}

function ordenTemas() {
  const orden = [];
  for (const m of (S.plan?.materias || [])) {
    for (const t of (m.temas || [])) orden.push({ materia: m.materia, tema: t.titulo, puntos: t.puntos || [] });
  }
  return orden;
}

function htmlMateria(m) {
  const temas = m.temas || [];
  const hechos = temas.filter((t) => estaHecho(m.materia, t.titulo)).length;
  const pct = temas.length ? Math.round((100 * hechos) / temas.length) : 0;
  const act = S.abierta;
  let cuerpo;
  if (temas.length) {
    cuerpo = `<ol class="temas">` + temas.map((t, i) => {
      const hecho = estaHecho(m.materia, t.titulo);
      const activo = act && act.materia === m.materia && act.tema === t.titulo;
      return `<li><button type="button" class="tema-btn ${hecho ? "hecho" : ""} ${t.leccion_generada ? "lista" : ""} ${activo ? "activo" : ""}"
                data-materia="${esc(m.materia)}" data-i="${i}">
                <span class="tema-marca">${hecho ? "✓" : ""}</span><span>${esc(t.titulo)}</span></button></li>`;
    }).join("") + `</ol>`;
  } else if (m.sin_guia) {
    cuerpo = `<p class="sin-guia">La guía oficial cargada no trae esta materia. Cambia la fuente a «Automática» o «IA libre» para estudiarla.</p>`;
  } else {
    cuerpo = `<button type="button" class="btn-accion" data-accion="temario" data-materia="${esc(m.materia)}">Preparar temario</button>`;
  }
  return `
    <details class="materia" data-materia="${esc(m.materia)}" ${S.abiertas.has(m.materia) ? "open" : ""}>
      <summary>
        <div class="materia-fila">
          <span class="materia-nombre">${esc(m.materia)}</span>
          <span class="chip amarillo">${esc(m.peso_pct)}% del examen</span>${m.fuente === "guia" && temas.length ? `<span class="chip guia">guía</span>` : ""}
        </div>
        <div class="materia-fila">
          <div class="barra" style="flex:1"><span style="width:${pct}%"></span></div>
          <span class="chip ${pct === 100 ? "verde" : ""}">${temas.length ? `${hechos}/${temas.length}` : "sin temario"}</span>
        </div>
      </summary>
      <div class="materia-cuerpo">${cuerpo}</div>
    </details>`;
}

function renderPlan() {
  const v = $("planVista");
  document.querySelectorAll(".tab").forEach((b) => {
    const activa = b.dataset.modo === S.modo;
    b.classList.toggle("activa", activa);
    b.setAttribute("aria-selected", String(activa));
  });

  if (S.modo === "tema") return renderFormTema(v);

  if (!S.ctx) {
    v.innerHTML = `<p class="aviso-plan">No se pudo cargar tu ruta de estudio. Revisa que el servidor esté encendido.</p>
      <button type="button" class="btn-accion" data-accion="reintentar" style="margin-top:.7rem">Reintentar</button>`;
    return;
  }
  if (!S.ctx.reglas_aplicadas || !S.plan) {
    v.innerHTML = `<p class="aviso-plan">${esc(S.ctx.aviso || "No hay reglas oficiales para tu universidad o área.")}
      Puedes estudiar cualquier tema con la pestaña «Un tema».</p>`;
    return;
  }

  const faltan = S.plan.materias.filter((m) => !m.temario_generado && !m.sin_guia).length;
  const bloqueGuia = S.plan.guia
    ? `<div class="plan-guia">📚 ${esc(S.plan.guia.titulo)}${S.plan.guia.paginas ? ` · ${esc(S.plan.guia.paginas)} págs.` : ""}</div>` : "";
  if (S.modo === "curso") {
    v.innerHTML = `
      ${bloqueGuia}
      <p class="plan-resumen">${esc(S.ctx.universidad)} · ${esc(S.perfil.areaNombre || S.ctx.area)}<br>
        ${S.plan.materias.length} materias, ${S.ctx.total_reactivos} reactivos. Ordenadas por lo que más pesa en el examen.</p>
      ${faltan ? `<button type="button" class="btn-accion amarillo" data-accion="todo">Preparar todo el curso (${faltan} temarios)</button>` : ""}
      ${S.plan.materias.map(htmlMateria).join("")}`;
  } else {
    const opciones = S.plan.materias.map((m) =>
      `<option value="${esc(m.materia)}" ${m.materia === S.materiaSel ? "selected" : ""}>${esc(m.materia)}</option>`).join("");
    const m = S.plan.materias.find((x) => x.materia === S.materiaSel) || S.plan.materias[0];
    S.abiertas.add(m.materia);
    v.innerHTML = `
      ${bloqueGuia}
      <div class="form-tema"><label>Materia
        <select id="selMateria">${opciones}</select></label></div>
      ${htmlMateria(m)}`;
  }
}

function renderFormTema(v) {
  const reglas = S.ctx && S.ctx.reglas_aplicadas;
  const campoMateria = reglas
    ? `<label>Materia (opcional)
         <select id="fMateria"><option value="">— Sin materia —</option>
         ${S.ctx.materias.map((m) => `<option value="${esc(m.materia)}">${esc(m.materia)}</option>`).join("")}</select></label>`
    : `<label>Materia (opcional)<input type="text" id="fMateria" maxlength="80" placeholder="Ej. Física"></label>`;
  v.innerHTML = `
    <form class="form-tema" id="formTema">
      <p class="plan-resumen">Escribe cualquier tema y tu tutor te prepara una lección con ejemplos y práctica.</p>
      <label>Tema<input type="text" id="fTema" maxlength="160" required placeholder="Ej. Leyes de Newton, Derivadas…"></label>
      ${campoMateria}
      <button type="submit" class="btn-accion amarillo">Explícamelo</button>
    </form>`;
  const suggestedTopic = new URLSearchParams(location.search).get("tema");
  if (suggestedTopic) $("fTema").value = suggestedTopic.trim().slice(0, 160);
}

async function prepararTemario(materia) {
  if (S.ocupado) return toast("Espera a que termine la tarea en curso.");
  if (!requiereIA()) return;
  S.ocupado = true;
  const ctl = estadoPlan(`Preparando el temario de ${materia}…`);
  try {
    await tutorTemario({ ...baseReq(), materia, ...ia() }, ctl.signal);
    await refrescarPlan();
    S.abiertas.add(materia);
  } catch (e) {
    toast(esAbort(e) ? "Cancelado" : `No se pudo preparar el temario: ${e.message}`, 6000);
  } finally {
    ctl.detener();
    S.ocupado = false;
    estadoPlan(null);
    renderPlan();
  }
}

async function prepararTodo() {
  if (S.ocupado) return toast("Espera a que termine la tarea en curso.");
  const pendientes = S.plan.materias.filter((m) => !m.temario_generado && !m.sin_guia).map((m) => m.materia);
  if (!pendientes.length || !requiereIA()) return;
  S.ocupado = true;
  try {
    for (let i = 0; i < pendientes.length; i++) {
      const ctl = estadoPlan(`Temarios ${i + 1}/${pendientes.length}: ${pendientes[i]}…`);
      try {
        await tutorTemario({ ...baseReq(), materia: pendientes[i], ...ia() }, ctl.signal);
      } finally { ctl.detener(); }
      await refrescarPlan();
      renderPlan();
    }
    toast("¡Curso listo! Elige un tema para empezar.");
  } catch (e) {
    toast(esAbort(e) ? "Cancelado" : `Se detuvo: ${e.message}`, 6000);
  } finally {
    S.ocupado = false;
    estadoPlan(null);
    renderPlan();
  }
}

const baseReq = () => ({ universidad: S.perfil.universidad, area: S.perfil.area });

// ── Lección ───────────────────────────────────────────────────────────────
async function abrirLeccion({ materia = null, tema, puntos = [], regenerar = false }) {
  if (!requiereIA()) return;
  const token = ++S.token;
  S.abierta = { materia, tema, puntos, datos: null };
  renderPlan();
  renderChat();
  cerrarChatMovil();
  const c = $("contenido");
  const ctl = mostrarCarga(c, `Preparando la lección «${tema}»…`);
  try {
    const datos = await tutorLeccion({
      ...baseReq(), materia, tema, puntos, regenerar, practica: 4, ...ia(),
    }, ctl.signal);
    if (token !== S.token) return;               // el alumno abrió otra lección mientras tanto
    ctl.detener();
    S.abierta.datos = datos;
    marcarLeccionGenerada(materia, tema);
    renderLeccion();
    renderPlan();
  } catch (e) {
    ctl.detener();
    if (token !== S.token) return;
    if (esAbort(e)) {
      c.innerHTML = `<div class="bienvenida"><h2>Cancelado</h2><p>No se generó la lección. Puedes volver a intentarlo cuando quieras.</p></div>`;
    } else {
      c.innerHTML = `<div class="error-caja"><h3>No se pudo preparar la lección</h3><p>${esc(e.message)}</p>
        <button type="button" class="btn-accion" id="btnReintentarLeccion">Reintentar</button></div>`;
      $("btnReintentarLeccion").addEventListener("click", () => abrirLeccion({ materia, tema, puntos, regenerar }));
    }
  }
}

function marcarLeccionGenerada(materia, tema) {
  const m = S.plan?.materias.find((x) => x.materia === materia);
  const t = m?.temas?.find((x) => x.titulo === tema);
  if (t) t.leccion_generada = true;
}

function renderLeccion() {
  const { materia, tema, datos } = S.abierta;
  const c = $("contenido");
  c.innerHTML = `
    <article class="leccion">
      <div class="leccion-top">
        <div class="migas">${materia ? `${esc(materia)} › ` : ""}<strong>${esc(tema)}</strong></div>
        <div class="chips">
          ${datos.fuente === "guia" ? `<span class="chip guia">📚 guía${datos.paginas ? ` · págs. ${esc(datos.paginas)}` : ""}</span>` : ""}
          <span class="chip">${esc(datos.modelo)}</span>
          ${datos.cache ? `<span class="chip verde">guardada</span>` : `<span class="chip amarillo">recién generada</span>`}
        </div>
      </div>
      <div class="aviso-ia ${datos.fuente === "guia" ? "guia" : ""}">${esc(datos.aviso || "")}</div>
      ${datos.estructura_ok === false
        ? `<div class="aviso-ia">La IA no respetó el formato de la lección y puede verse desordenada. Prueba «Regenerar lección» o usa un modelo más grande.</div>` : ""}
      <div class="md" id="mdLeccion"></div>
      <section class="practica" id="practica"></section>
      <div class="acciones" id="acciones"></div>
    </article>`;
  $("mdLeccion").innerHTML = renderMd(datos.markdown);
  renderPractica(datos);
  renderAcciones();
  c.scrollTop = 0;
}

function renderPractica(datos) {
  const sec = $("practica");
  sec.innerHTML = "";
  sec.append(el("h3", "Practica lo aprendido"));
  const qs = datos.practica || [];
  if (!qs.length) {
    sec.append(el("p", "Aún no hay preguntas de práctica para este tema.", "practica-nota"));
    return;
  }
  if (!datos.practica_por_tema) {
    sec.append(el("p", "Todavía no hay preguntas de este tema en el banco: estas son de la misma materia.", "practica-nota"));
  }
  qs.forEach((q, qi) => {
    const caja = el("div", "", "pregunta");
    caja.append(el("div", `${qi + 1}. ${q.pregunta}`, "pregunta-texto"));
    (q.opciones || []).forEach((op, oi) => {
      const letra = String.fromCharCode(65 + oi);
      const lab = el("label", "", "opcion");
      lab.dataset.letra = letra;
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = `p-${qi}`;
      radio.value = letra;
      lab.append(radio, el("span", letra, "letra"), el("span", String(op)));
      caja.append(lab);
    });
    sec.append(caja);
  });

  const pie = el("div", "", "practica-pie");
  const btn = el("button", "Comprobar respuestas", "btn-accion amarillo");
  btn.type = "button";
  const res = el("span", "", "resultado-practica");
  pie.append(btn, res);
  sec.append(pie);

  btn.addEventListener("click", async () => {
    const respuestas = {};
    qs.forEach((q, qi) => {
      const sel = sec.querySelector(`input[name="p-${qi}"]:checked`);
      if (sel) respuestas[q.id] = sel.value;
    });
    if (!Object.keys(respuestas).length) return toast("Responde al menos una pregunta.");
    btn.disabled = true;
    try {
      const r = await verificarRespuestas(respuestas);
      for (const x of r.resultados) {
        const qi = qs.findIndex((q) => String(q.id) === String(x.id));
        if (qi < 0) continue;
        sec.querySelectorAll(`input[name="p-${qi}"]`).forEach((i) => { i.disabled = true; });
        sec.querySelectorAll(`input[name="p-${qi}"]`).forEach((i) => {
          const lab = i.closest("label");
          if (lab.dataset.letra === x.respuesta_correcta) lab.classList.add("correcta");
          else if (!x.correcto && lab.dataset.letra === x.respuesta_usuario) lab.classList.add("incorrecta");
        });
      }
      res.textContent = `${r.correctas} de ${r.total} correctas`;
    } catch (e) {
      toast(e.message, 5000);
      btn.disabled = false;
    }
  });
}

function renderAcciones() {
  const { materia, tema, puntos } = S.abierta;
  const caja = $("acciones");
  caja.innerHTML = "";
  const hecho = estaHecho(materia, tema);
  const bHecho = el("button", hecho ? "✓ Completada (quitar)" : "Marcar como completada", `btn-accion ${hecho ? "sec" : "amarillo"}`);
  bHecho.type = "button";
  bHecho.addEventListener("click", () => {
    const k = claveTema(materia, tema);
    if (S.progreso.has(k)) S.progreso.delete(k); else S.progreso.add(k);
    guardarProgreso();
    renderAcciones();
    renderPlan();
  });
  caja.append(bHecho);

  const orden = ordenTemas();
  const i = orden.findIndex((o) => o.materia === materia && o.tema === tema);
  if (i >= 0 && orden[i + 1]) {
    const sig = orden[i + 1];
    const bSig = el("button", `Siguiente: ${sig.tema} →`, "btn-accion");
    bSig.type = "button";
    bSig.addEventListener("click", () => abrirLeccion(sig));
    caja.append(bSig);
  }

  const bPreg = el("button", "Preguntar al tutor", "btn-accion sec");
  bPreg.type = "button";
  bPreg.addEventListener("click", () => { abrirChatMovil(); $("chatTexto").focus(); });
  const bReg = el("button", "Regenerar lección", "btn-accion sec");
  bReg.type = "button";
  bReg.addEventListener("click", () => {
    if (confirm("¿Generar de nuevo la lección? La actual se reemplazará.")) {
      abrirLeccion({ materia, tema, puntos, regenerar: true });
    }
  });
  caja.append(bPreg, bReg);
}

// ── Chat ──────────────────────────────────────────────────────────────────
const claveChat = () => (S.abierta ? claveTema(S.abierta.materia, S.abierta.tema)
  : S.explicar ? `pregunta|${S.explicar.id}` : "general");
function chatActual() {
  const k = claveChat();
  if (!S.chats.has(k)) S.chats.set(k, []);
  return S.chats.get(k);
}

function renderChat() {
  const caja = $("chatMensajes");
  caja.innerHTML = "";
  $("chatTema").textContent = S.abierta ? S.abierta.tema : S.explicar ? "Pregunta de tu examen" : "Pregunta lo que quieras";
  const hist = chatActual();
  if (!hist.length) {
    caja.append(el("div",
      S.abierta
        ? `Hola, soy Maestro Lumina. Pregúntame lo que no entiendas de «${S.abierta.tema}».`
        : S.explicar ? "Estoy revisando la pregunta que fallaste…"
        : "Hola, soy Maestro Lumina. Elige un tema o pregúntame lo que quieras estudiar.",
      "burbuja sistema"));
  }
  for (const m of hist) {
    if (m.rol === "usuario") caja.append(el("div", m.texto, "burbuja usuario"));
    else {
      const b = el("div", "", "burbuja tutor");
      b.innerHTML = renderMd(m.texto);
      if (m.fuente === "guia") b.append(el("div", `📚 Guía oficial${m.paginas ? `, págs. ${m.paginas}` : ""}`, "chat-fuente"));
      caja.append(b);
    }
  }
  if (S.chatError && S.chatError.clave === claveChat()) {
    const b = el("div", "", "burbuja error");
    b.append(el("div", S.chatError.mensaje));
    const r = el("button", "Reintentar", "btn-accion");
    r.type = "button";
    r.style.width = "auto";
    r.addEventListener("click", () => { S.chatError = null; pedirRespuesta(); });
    b.append(r);
    caja.append(b);
  }
  caja.scrollTop = caja.scrollHeight;
}

async function enviarChat(texto) {
  texto = texto.trim();
  if (!texto || S.chatOcupado) return;
  if (!requiereIA()) return;
  S.chatError = null;
  chatActual().push({ rol: "usuario", texto });
  $("chatTexto").value = "";
  renderChat();
  await pedirRespuesta();
}

async function pedirRespuesta() {
  if (S.chatOcupado) return;
  S.chatOcupado = true;
  const clave = claveChat();
  const hist = chatActual();
  const ctx = S.abierta;
  setChatActivo(false);

  const ctl = new AbortController();
  const t0 = Date.now();
  const pens = el("div", "", "burbuja pensando");
  pens.innerHTML = `<div class="spinner mini" aria-hidden="true"></div><span></span>
                    <button class="btn-mini" type="button">Cancelar</button>`;
  const span = pens.querySelector("span");
  const pintar = () => { span.textContent = `Pensando… ${fmtTiempo((Date.now() - t0) / 1000)}`; };
  pintar();
  const id = setInterval(pintar, 500);
  pens.querySelector("button").addEventListener("click", () => ctl.abort());
  $("chatMensajes").append(pens);
  $("chatMensajes").scrollTop = $("chatMensajes").scrollHeight;

  try {
    const r = await tutorChat({
      ...baseReq(),
      materia: ctx ? ctx.materia : (S.explicar ? materiaValida(S.explicar.materia) : null),
      tema: ctx ? ctx.tema : null,
      mensajes: hist.map(({ rol, texto }) => ({ rol, texto })),
      ...ia(),
    }, ctl.signal);
    hist.push({ rol: "asistente", texto: r.respuesta, fuente: r.fuente, paginas: r.paginas });
  } catch (e) {
    S.chatError = { clave, mensaje: esAbort(e) ? "Cancelaste la respuesta." : e.message };
  } finally {
    clearInterval(id);
    S.chatOcupado = false;
    setChatActivo(true);
    if (claveChat() === clave) renderChat();
  }
}

function setChatActivo(activo) {
  $("btnEnviar").disabled = !activo;
  $("chatRapidas").querySelectorAll("button").forEach((b) => { b.disabled = !activo; });
}

const abrirChatMovil = () => { $("panelChat").classList.add("abierto"); $("btnChatToggle").setAttribute("aria-expanded", "true"); };
const cerrarChatMovil = () => { $("panelChat").classList.remove("abierto"); $("btnChatToggle").setAttribute("aria-expanded", "false"); };

// ── Pregunta fallada en el examen: «Explícame esta» ───────────────────────
const LS_EXPLICAR = "tutor_explicar_v1";
const LETRAS = ["A", "B", "C", "D"];

/** Sólo se envía una materia que exista en el área del alumno (si no, el servidor la rechaza). */
function materiaValida(materia) {
  if (!materia || !S.ctx || !S.ctx.reglas_aplicadas) return null;
  const m = S.ctx.materias.find((x) => x.materia.toLowerCase() === String(materia).toLowerCase());
  return m ? m.materia : null;
}

/** Lee (y borra) lo que dejó el examen. Descarta datos viejos o mal formados. */
function leerExplicar() {
  let raw = null;
  try {
    raw = sessionStorage.getItem(LS_EXPLICAR);
    sessionStorage.removeItem(LS_EXPLICAR);
  } catch (_) { return null; }
  if (!raw) return null;
  try {
    const p = JSON.parse(raw);
    const ok = p && typeof p.pregunta === "string" && p.pregunta.trim()
      && Array.isArray(p.opciones) && p.opciones.length >= 2 && p.opciones.length <= 4
      && /^[A-D]$/.test(p.correcta || "") && LETRAS.indexOf(p.correcta) < p.opciones.length
      && (p.marcada == null || /^[A-D]$/.test(p.marcada));
    if (!ok || (p.creado && Date.now() - p.creado > 3600000)) return null;
    p.id = String(p.id || p.creado || Date.now());
    return p;
  } catch (_) { return null; }
}

/** Mensaje que se le manda al tutor: lleva la respuesta correcta del banco, para que no la adivine. */
function mensajeExplicar(p) {
  const corto = (t, n) => (t.length > n ? `${t.slice(0, n)}…` : t);
  const ops = p.opciones.map((o, i) => `${LETRAS[i]}) ${corto(String(o), 200)}`).join("\n");
  const iC = LETRAS.indexOf(p.correcta);
  return `Fallé esta pregunta de mi examen y quiero entenderla.\n\n`
    + `Pregunta: ${corto(p.pregunta, 700)}\n${ops}\n\n`
    + `${p.marcada ? `Yo marqué la ${p.marcada}. ` : ""}La respuesta correcta es la ${p.correcta}) ${corto(String(p.opciones[iC]), 200)}.\n\n`
    + `Explícame paso a paso por qué esa es la correcta y en qué me equivoqué.`;
}

function renderExplicar() {
  const p = S.explicar;
  const c = $("contenido");
  c.innerHTML = "";
  const art = el("article", "", "leccion");
  const top = el("div", "", "leccion-top");
  top.append(el("div", `Pregunta de tu examen${p.materia ? ` · ${p.materia}` : ""}`, "migas"));
  art.append(top);

  const caja = el("div", "", "pregunta");
  caja.append(el("div", p.pregunta, "pregunta-texto"));
  p.opciones.forEach((op, i) => {
    const letra = LETRAS[i];
    const lab = el("div", "", `opcion${letra === p.correcta ? " correcta" : letra === p.marcada ? " incorrecta" : ""}`);
    lab.append(el("span", letra, "letra"), el("span", String(op)));
    caja.append(lab);
  });
  art.append(caja);
  art.append(el("p", p.marcada
    ? `Marcaste la ${p.marcada} (en rojo); la correcta es la ${p.correcta} (en verde). El tutor te la explica en el chat.`
    : `La correcta es la ${p.correcta} (en verde). El tutor te la explica en el chat.`, "practica-nota"));

  const acciones = el("div", "", "acciones");
  const mat = materiaValida(p.materia);
  if (mat) {
    const b = el("button", `Estudiar ${mat} en el curso`, "btn-accion amarillo");
    b.type = "button";
    b.addEventListener("click", () => {
      S.modo = "materia";
      S.materiaSel = mat;
      S.abiertas.add(mat);
      renderPlan();
    });
    acciones.append(b);
  }
  art.append(acciones);
  c.append(art);
}

// ── Eventos ───────────────────────────────────────────────────────────────
function enlazarEventos() {
  $("btnVolver").addEventListener("click", () => { window.location.href = "dashboard.html"; });
  $("btnChatToggle").addEventListener("click", () => {
    if ($("panelChat").classList.contains("abierto")) cerrarChatMovil(); else abrirChatMovil();
  });
  $("btnChatCerrar").addEventListener("click", cerrarChatMovil);

  $("selProveedor").addEventListener("change", () => { poblarModelos(); guardarAjustes(); });
  $("selModelo").addEventListener("change", guardarAjustes);
  $("selFuente").addEventListener("change", cambiarFuente);
  $("btnRecargarIA").addEventListener("click", cargarProveedores);

  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
    S.modo = b.dataset.modo;
    renderPlan();
  }));

  const vista = $("planVista");
  vista.addEventListener("click", (ev) => {
    const tema = ev.target.closest(".tema-btn");
    if (tema) {
      const m = S.plan.materias.find((x) => x.materia === tema.dataset.materia);
      const t = m && m.temas[Number(tema.dataset.i)];
      if (t) abrirLeccion({ materia: m.materia, tema: t.titulo, puntos: t.puntos || [] });
      return;
    }
    const acc = ev.target.closest("[data-accion]");
    if (!acc) return;
    if (acc.dataset.accion === "temario") prepararTemario(acc.dataset.materia);
    else if (acc.dataset.accion === "todo") prepararTodo();
    else if (acc.dataset.accion === "reintentar") cargarContexto();
  });
  // "toggle" no burbujea: se escucha en captura para recordar qué materias están abiertas
  vista.addEventListener("toggle", (ev) => {
    const d = ev.target;
    if (d.matches && d.matches("details.materia")) {
      if (d.open) S.abiertas.add(d.dataset.materia); else S.abiertas.delete(d.dataset.materia);
    }
  }, true);
  vista.addEventListener("change", (ev) => {
    if (ev.target.id === "selMateria") { S.materiaSel = ev.target.value; renderPlan(); }
  });
  vista.addEventListener("submit", (ev) => {
    if (ev.target.id !== "formTema") return;
    ev.preventDefault();
    const tema = $("fTema").value.trim();
    if (tema.length < 2) return toast("Escribe un tema.");
    const materia = ($("fMateria").value || "").trim() || null;
    abrirLeccion({ materia, tema });
  });

  $("btnEnviar").addEventListener("click", () => enviarChat($("chatTexto").value));
  $("chatTexto").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); enviarChat($("chatTexto").value); }
  });
  $("chatRapidas").addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-q]");
    if (b) enviarChat(b.dataset.q);
  });
}

// ── Arranque ──────────────────────────────────────────────────────────────
async function init() {
  let autenticado = false;
  try {
    if (typeof isUserAuthenticated === "function") autenticado = await isUserAuthenticated();
  } catch (e) { console.error("Error al validar la sesión:", e); }
  if (!autenticado) { window.location.replace("login.html"); return; }
  document.body.style.visibility = "visible";

  S.perfil = leerPerfil();
  $("ctxPerfil").textContent =
    `${S.perfil.nombre} · ${S.perfil.universidad}${S.perfil.areaNombre ? ` · ${S.perfil.areaNombre}` : ""}`;
  cargarProgreso();
  const guardado = cargarAjustes();
  if (["auto", "guia", "libre"].includes(guardado.fuente)) $("selFuente").value = guardado.fuente;
  enlazarEventos();
  S.explicar = leerExplicar();
  if (new URLSearchParams(location.search).get("tema")?.trim()) S.modo = "tema";
  renderChat();
  await Promise.all([cargarProveedores(), cargarContexto()]);
  if (S.explicar) {
    renderExplicar();
    renderChat();
    abrirChatMovil();
    const msg = mensajeExplicar(S.explicar);
    $("chatTexto").value = msg;          // si la IA no está disponible, queda escrito para enviarlo después
    await enviarChat(msg);
  }
}

init();
