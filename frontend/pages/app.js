/* ═══════════════════════════════════════════════════════════════════════
   app.js — Dashboard CRYSTAL
   Gestión de perfil, navegación y conexión con la API
═══════════════════════════════════════════════════════════════════════ */

// ── Estado global del perfil ──────────────────────────────────────────
const perfil = {
  nombre: 'Usuario',
  correo: 'usuario@correo.com',
  universidad: 'UNAM',
  uniCompleto: 'Universidad Nacional Autónoma de México',
  uniImage: 'UNAM.png',
  area: null,
  areaName: 'Área Académica',
  profileImage: null,
};

// Imágenes de perfil disponibles (avatares)
const imagenesPerfil = [
  'ahri.jpg', 'aurelio_sol.jpg', 'cepibolla.jpeg', 'diku.jpg', 'ekko.jpg',
  'gato1.jpg', 'gato2.jpg', 'gato_gojo.jpg', 'gato_maid.jpg', 'gato_pasto.jpg',
  'godman.jpg', 'jolunai.jpg', 'kirbo.jpg', 'kirby.jpeg', 'lisandra.jpg',
  'meowl.jpg', 'mimikiu.jpg', 'reze.jpg', 'silly.jpg', 'tresh.jpg',
];

let perfilPendiente = {};

// ── Helpers DOM ───────────────────────────────────────────────────────
function $(id) { return document.getElementById(id); }

const dom = {
  displayName: () => $('displayName'),
  displayEmail: () => $('displayEmail'),
  greetingName: () => $('greetingName'),
  avatarInitials: () => $('avatarInitials'),
  avatarPhoto: () => $('avatarPhoto'),
  uniLogo: () => $('uniLogo'),
  uniName: () => $('uniName'),
  uniSub: () => $('uniSub'),
  areaLogo: () => $('areaLogo'),
  areaName: () => $('areaName'),
  areaSub: () => $('areaSub'),
  modalAjustes: () => $('modalAjustes'),
  inputNombre: () => $('inputNombre'),
  inputCorreo: () => $('inputCorreo'),
  inputUniversidad: () => $('inputUniversidad'),
  inputArea: () => $('inputArea'),
  previewInitials: () => $('previewInitials'),
  previewPhoto: () => $('previewPhoto'),
  modalGallery: () => $('modalGallery'),
  galleryGrid: () => $('galleryGrid'),
  modalConfirm: () => $('modalConfirm'),
  confirmChanges: () => $('confirmChanges'),
  toast: () => $('toast'),
};

// ══════════════════════════════════════════════════════════════════════
//  MÉTODOS DE PERFIL
// ══════════════════════════════════════════════════════════════════════

function cambiarNombre(nombre) {
  const n = nombre.trim();
  if (!n) return;
  perfil.nombre = n;
  const dn = dom.displayName(); if (dn) dn.textContent = n;
  const gn = dom.greetingName(); if (gn) gn.textContent = n;
  actualizarIniciales(n);
}

function cambiarCorreo(correo) {
  const c = correo.trim();
  if (!c) return;
  perfil.correo = c;
  const de = dom.displayEmail(); if (de) de.textContent = c;
}

/**
 * Actualiza la universidad.
 * Acepta tanto un código simple ("UNAM") como "UNAM|Nombre completo".
 */
function cambiarUniversidad(valor) {
  if (!valor) return;

  let codigo, nombre, imagen;

  if (valor.includes('|')) {
    // Formato antiguo "UNAM|Universidad Nacional..."
    [codigo, ...rest] = valor.split('|');
    nombre = rest.join('|');
  } else {
    codigo = valor;
    nombre = null;
  }

  // Usar datos de universities-areas.js si están disponibles
  const uniInfo = (typeof getUniversityInfo === 'function') ? getUniversityInfo(codigo) : null;
  nombre = nombre || (uniInfo ? uniInfo.name : codigo);
  imagen = uniInfo ? uniInfo.image : `${codigo}.png`;

  perfil.universidad = codigo;
  perfil.uniCompleto = nombre;
  perfil.uniImage = imagen;

  const uniLogo = dom.uniLogo(); if (uniLogo) uniLogo.textContent = codigo;
  const uniName = dom.uniName(); if (uniName) uniName.textContent = codigo;
  const uniSub = dom.uniSub(); if (uniSub) uniSub.textContent = nombre;

  actualizarImagenUniversidad();
}

function actualizarImagenUniversidad() {
  const uniLogoElement = dom.uniLogo();
  if (!uniLogoElement) return;

  const existing = uniLogoElement.querySelector('img');
  if (existing) existing.remove();

  const imagenPath = `../assets/images/${perfil.uniImage}`;
  const img = document.createElement('img');
  img.src = imagenPath;
  img.alt = perfil.uniCompleto;
  img.style.cssText = 'width:100%;height:100%;object-fit:contain;';
  img.onerror = () => { img.style.display = 'none'; uniLogoElement.textContent = perfil.universidad; };

  uniLogoElement.textContent = '';
  uniLogoElement.appendChild(img);
}

function cambiarArea(valor) {
  if (!valor) return;
  const [codigo, ...rest] = valor.split('|');
  const nombre = rest.join('|') || codigo;
  perfil.area = codigo;
  perfil.areaName = nombre;

  const al = dom.areaLogo(); if (al) al.textContent = codigo.substring(0, 4).toUpperCase();
  const an = dom.areaName(); if (an) an.textContent = nombre;
  const as = dom.areaSub(); if (as) as.textContent = perfil.uniCompleto;
}

function cambiarFotografia(imageName) {
  perfil.profileImage = imageName;
  const foto = dom.avatarPhoto();
  if (!foto) return;
  if (imageName) {
    foto.src = `assets/user_icons/${imageName}`;
    foto.classList.add('visible');
    document.querySelectorAll('.avatar-initials').forEach(el => el.classList.add('hidden'));
  } else {
    foto.src = '';
    foto.classList.remove('visible');
    document.querySelectorAll('.avatar-initials').forEach(el => el.classList.remove('hidden'));
  }
}

// ── Detección de cambios ──────────────────────────────────────────────
function detectarCambios() {
  const cambios = [];
  if (perfilPendiente.nombre !== undefined && perfilPendiente.nombre !== perfil.nombre)
    cambios.push({ key: 'Nombre', val: perfilPendiente.nombre });
  if (perfilPendiente.correo !== undefined && perfilPendiente.correo !== perfil.correo)
    cambios.push({ key: 'Correo', val: perfilPendiente.correo });
  if (perfilPendiente.universidad !== undefined && perfilPendiente.universidad !== perfil.universidad)
    cambios.push({ key: 'Universidad', val: perfilPendiente.universidad });
  if (perfilPendiente.area !== undefined && perfilPendiente.area !== perfil.area)
    cambios.push({ key: 'Área Académica', val: perfilPendiente.areaName ?? perfilPendiente.area });
  if (perfilPendiente.profileImage !== undefined && perfilPendiente.profileImage !== perfil.profileImage)
    cambios.push({ key: 'Foto', val: perfilPendiente.profileImage ? 'Imagen seleccionada' : 'Eliminada' });
  return cambios;
}

function confirmarCambios() {
  const cambios = detectarCambios();
  if (cambios.length === 0) { mostrarToast('Sin cambios que guardar.'); return; }

  const container = dom.confirmChanges();
  if (container)
    container.innerHTML = cambios
      .map(c => `<div class="change-row"><span class="change-key">${c.key}</span><span class="change-val">${c.val}</span></div>`)
      .join('');

  cerrarModal('modalAjustes');
  abrirModal('modalConfirm');
}

let guardandoPerfil = false;

async function guardarPerfil() {
  if (guardandoPerfil || !detectarCambios().length) return;
  guardandoPerfil = true;
  try {
    const datos = { ...perfilPendiente };
    const uid = localStorage.getItem('userId');
    if (!uid || typeof updateUserProfile !== 'function') {
      return mostrarToast('Vuelve a iniciar sesión para guardar.');
    }
    if (datos.correo !== undefined && datos.correo !== perfil.correo) {
      if (detectarCambios().length > 1) return mostrarToast('Cambia el correo por separado.');
      if (window.firebase?.auth?.().currentUser?.uid !== uid) return mostrarToast('Vuelve a iniciar sesión.');
      const result = await updateUserEmail(datos.correo);
      if (result.success) {
        perfilPendiente = {};
        cerrarModal('modalConfirm');
      }
      return mostrarToast(result.message);
    }
    const result = await updateUserProfile(uid, cambiosDePerfil(datos));
    if (!result.success) return mostrarToast(result.message);
    const u = result.profile;
    cambiarNombre(u.name);
    cambiarCorreo(u.email);
    cambiarUniversidad(u.university);
    cambiarArea(u.area ? u.area + '|' + (u.areaName || u.area) : '|Área Académica');
    cambiarFotografia(u.user_icon || u.profileImage || null);
    sincronizarPreviewFoto(perfil.profileImage);
    perfilPendiente = {};
    cerrarModal('modalConfirm');
    mostrarToast(result.message);
  } catch (error) {
    mostrarToast('No se pudo confirmar el perfil. Recarga la página.');
  } finally {
    guardandoPerfil = false;
  }
}

// ── Helpers UI ────────────────────────────────────────────────────────
function actualizarIniciales(nombre) {
  const tokens = String(nombre || '').trim().split(/\s+/).filter(Boolean);
  const ini = tokens.length >= 2
    ? (tokens[0][0] + tokens[1][0]).toUpperCase()
    : (nombre || 'US').substring(0, 2).toUpperCase();
  document.querySelectorAll('.avatar-initials').forEach(el => el.textContent = ini);
}

function sincronizarPreviewFoto(imageName) {
  const prev = dom.previewPhoto();
  if (!prev) return;
  if (imageName) {
    prev.src = `assets/user_icons/${imageName}`;
    prev.classList.add('visible');
  } else {
    prev.src = '';
    prev.classList.remove('visible');
  }
}

function abrirModal(id) { const m = $(id); if (m) m.classList.add('open'); }
function cerrarModal(id) { const m = $(id); if (m) m.classList.remove('open'); }

let toastTimer = null;
function mostrarToast(msg) {
  const t = dom.toast();
  if (!t) return;
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 3000);
}

// ── Modal de ajustes ──────────────────────────────────────────────────
function abrirModalAjustes() {
  const inputNombre = dom.inputNombre();
  const inputCorreo = dom.inputCorreo();
  const uniSel = dom.inputUniversidad();
  const areaSel = dom.inputArea();

  if (inputNombre) inputNombre.value = perfil.nombre;
  if (inputCorreo) inputCorreo.value = perfil.correo;
  if (uniSel) uniSel.value = perfil.universidad;

  poblarAreasEnModal(perfil.universidad);

  if (perfil.area && areaSel) {
    areaSel.value = `${perfil.area}|${perfil.areaName}`;
  }

  sincronizarPreviewFoto(perfil.profileImage);
  perfilPendiente = {};
  renderizarGaleria();
  abrirModal('modalAjustes');
}

function poblarAreasEnModal(universidadCodigo) {
  const areaSel = dom.inputArea();
  if (!areaSel) return;

  if (!universidadCodigo) {
    areaSel.innerHTML = '<option value="">— Primero selecciona una universidad —</option>';
    areaSel.disabled = true;
    return;
  }

  const areas = (typeof getAreasForUniversity === 'function') ? getAreasForUniversity(universidadCodigo) : [];
  if (areas && areas.length > 0) {
    areaSel.innerHTML = '<option value="">— Selecciona un área —</option>' +
      areas.map(a => `<option value="${a.code}|${a.name}">${a.name}</option>`).join('');
    areaSel.disabled = false;
  } else {
    areaSel.innerHTML = '<option value="">No hay áreas disponibles</option>';
    areaSel.disabled = true;
  }
}

// ── Temas (datos de ejemplo) ──────────────────────────────────────────
const temas = [
  { nombre: 'Matemáticas', pct: 82, nivel: 'high' },
  { nombre: 'Español', pct: 67, nivel: 'mid' },
  { nombre: 'Historia', pct: 45, nivel: 'low' },
  { nombre: 'Ciencias', pct: 71, nivel: 'mid' },
  { nombre: 'Geografía', pct: 38, nivel: 'low' },
];

function renderizarTemas() {
  const lista = $('temaList');
  const badge = $('temasBadge');
  if (!lista) return;
  lista.innerHTML = temas.map(t => `
    <div class="tema-item">
      <span class="tema-name">${t.nombre}</span>
      <div class="tema-bar-wrap">
        <div class="tema-bar ${t.nivel}" style="width:${t.pct}%"></div>
      </div>
      <span class="tema-pct">${t.pct}%</span>
    </div>`).join('');
  if (badge) badge.textContent = `${temas.length} activos`;
}

// ── Galería de imágenes ───────────────────────────────────────────────
function renderizarGaleria() {
  const grid = dom.galleryGrid();
  if (!grid) return;
  grid.innerHTML = imagenesPerfil.map(img => `
    <div class="gallery-item ${perfil.profileImage === img ? 'selected' : ''}" data-image="${img}">
      <img src="assets/user_icons/${img}" alt="${img}" loading="lazy"/>
      <div class="gallery-item-overlay">
        <svg viewBox="0 0 24 24" fill="currentColor" class="gallery-checkmark">
          <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/>
        </svg>
      </div>
    </div>`).join('');

  grid.querySelectorAll('.gallery-item').forEach(item => {
    item.addEventListener('click', () => seleccionarImagen(item.dataset.image));
  });
}

function seleccionarImagen(imageName) {
  perfilPendiente.profileImage = imageName;
  sincronizarPreviewFoto(imageName);
  const grid = dom.galleryGrid();
  if (grid) {
    grid.querySelectorAll('.gallery-item').forEach(item => {
      item.classList.toggle('selected', item.dataset.image === imageName);
    });
  }
  cerrarModal('modalGallery');
}

// ── Renderizar panel universidad ──────────────────────────────────────
function renderizarUniversidades() {
  const lista = $('universidadesList');
  if (!lista) return;
  const imagenPath = `assets/images/${perfil.uniImage}`;
  lista.innerHTML = `
    <div class="universidad-item">
      <div class="uni-item-image">
        <img src="${imagenPath}" alt="${perfil.uniCompleto}"
             onerror="this.style.display='none'">
      </div>
      <div class="uni-item-content">
        <h4 class="uni-item-name">${perfil.uniCompleto}</h4>
        <p  class="uni-item-code">Código: ${perfil.universidad}</p>
      </div>
    </div>`;
}

// ── Firebase ──────────────────────────────────────────────────────────
function obtenerPartesNombre(nombreCompleto) {
  const tokens = String(nombreCompleto || '').trim().split(/\s+/).filter(Boolean);
  const firstName = tokens.shift() || '';
  const lastName = tokens.join(' ');
  return { firstName, lastName };
}

function guardarUsuarioEnLocalStorage() {
  const { firstName, lastName } = obtenerPartesNombre(perfil.nombre);
  localStorage.setItem('currentUser', JSON.stringify({
    name: perfil.nombre,
    email: perfil.correo,
    university: perfil.universidad,
    universityName: perfil.uniCompleto,
    universityImage: perfil.uniImage,
    area: perfil.area,
    areaName: perfil.areaName,
    profileImage: perfil.profileImage,
    user_icon: perfil.profileImage,
    firstName, lastName,
  }));
}

function cambiosDePerfil(datos) {
  const patch = {};
  if (datos.nombre !== undefined && datos.nombre !== perfil.nombre) {
    patch.name = datos.nombre.trim();
    const { firstName, lastName } = obtenerPartesNombre(patch.name);
    patch.firstName = firstName;
    patch.lastName = lastName || null;
  }
  const university = datos.universidad || perfil.universidad;
  if (university !== perfil.universidad ||
      (datos.area !== undefined && datos.area !== perfil.area)) {
    const info = typeof getUniversityInfo === 'function' ? getUniversityInfo(university) : null;
    Object.assign(patch, {
      university, universityName: info?.name || university,
      universityImage: info?.image || university + '.png',
      area: datos.area || null, areaName: datos.area ? datos.areaName || datos.area : null,
    });
  }
  if (datos.profileImage !== undefined && datos.profileImage !== perfil.profileImage) {
    patch.user_icon = patch.profileImage = datos.profileImage || null;
  }
  return patch;
}

// ── Función para navegar al test ──────────────────────────────────────
function irAlTest(params = {}) {
  const area = params.area || perfil.area;   // el examen debe respetar el área del alumno
  const qs = new URLSearchParams({
    universidad: params.universidad || perfil.universidad,
    total: params.total || 10,
    nivel: params.nivel || 'mixto',
    ...(area ? { area } : {}),
    ...(params.modo ? { modo: params.modo } : {}),
    ...(params.origen ? { origen: params.origen } : {}),
  });
  window.location.href = `test.html?${qs.toString()}`;
}

// ══════════════════════════════════════════════════════════════════════
//  INICIALIZACIÓN
// ══════════════════════════════════════════════════════════════════════
document.addEventListener('DOMContentLoaded', async () => {

  // Verificar que exista una sesión antes de cargar el dashboard
  let autenticado = false;

  try {
    if (typeof isUserAuthenticated === 'function') {
      autenticado = await isUserAuthenticated();
    }
  } catch (error) {
    console.error('Error al validar la sesión:', error);
  }

  if (!autenticado) {
    window.location.replace('login.html');
    return;
  }

  // 1. Cargar datos de perfil: Firebase primero, localStorage como fallback
  const userId = localStorage.getItem('userId');
  let perfilCargado = false;

  if (userId && typeof getUserProfile === 'function') {
    try {
      const userProfile = await getUserProfile(userId);
      if (userProfile) {
        const u = userProfile;
        const fullName = [u.firstName, u.lastName].filter(Boolean).join(' ').trim();
        perfil.nombre = String(u.name || fullName || u.nombre || 'Usuario').trim();
        perfil.correo = String(u.email || 'usuario@correo.com').trim();
        perfil.universidad = String(u.university || 'UNAM').trim();
        perfil.uniCompleto = String(u.universityName || 'Universidad Nacional Autónoma de México').trim();
        perfil.uniImage = String(u.universityImage || 'UNAM.png').trim();
        perfil.area = u.area || null;
        perfil.areaName = String(u.areaName || 'Área Académica').trim();
        perfil.profileImage = u.user_icon || u.profileImage || null;
        perfilCargado = true;
        guardarUsuarioEnLocalStorage();
      }
    } catch (err) {
      console.warn('Firebase load error, using localStorage:', err);
    }
  }

  if (!perfilCargado) {
    try {
      const raw = localStorage.getItem('currentUser');
      const user = raw ? JSON.parse(raw) : null;
      if (user) {
        const fullName = [user.firstName, user.lastName].filter(Boolean).join(' ').trim();
        perfil.nombre = String(user.name || fullName || 'Usuario').trim();
        perfil.correo = String(user.email || 'usuario@correo.com').trim();
        perfil.universidad = String(user.university || 'UNAM').trim();
        perfil.uniCompleto = String(user.universityName || 'Universidad Nacional Autónoma de México').trim();
        perfil.uniImage = String(user.universityImage || 'UNAM.png').trim();
        perfil.area = user.area || null;
        perfil.areaName = String(user.areaName || 'Área Académica').trim();
        perfil.profileImage = user.user_icon || user.profileImage || null;
      }
    } catch (err) {
      console.warn('localStorage parse error:', err);
    }
  }

  // 2. Actualizar UI con datos de perfil
  const set = (id, val) => { const el = $(id); if (el) el.textContent = val; };
  set('displayName', perfil.nombre);
  set('displayEmail', perfil.correo);
  set('greetingName', perfil.nombre);
  set('uniLogo', perfil.universidad);
  set('uniName', perfil.universidad);
  set('uniSub', perfil.uniCompleto);

  // Área
  if (perfil.area && perfil.areaName) {
    set('areaLogo', perfil.area.substring(0, 4).toUpperCase());
    set('areaName', perfil.areaName);
    set('areaSub', perfil.uniCompleto);
  } else {
    set('areaLogo', 'ÁREA');
    set('areaName', 'Área Académica');
    set('areaSub', perfil.uniCompleto);
  }

  actualizarIniciales(perfil.nombre);
  if (perfil.profileImage) cambiarFotografia(perfil.profileImage);
  actualizarImagenUniversidad();
  renderizarTemas();
  renderizarUniversidades();

  // 3. ── Acciones de práctica y tutor ────────────────────────────────
  const acciones = {
    practicar: () => irAlTest(),
    'topico-especifico': () => irAlTest(),
    'tema-a-mejorar': () => irAlTest({ nivel: 'facil' }),
    'simulacro-completo': () => irAlTest({ modo: 'simulacro' }),
    'modo-tutor': () => { window.location.href = 'tutor.html'; },
  };

  for (const [id, accion] of Object.entries(acciones)) {
    const tarjeta = $(id);
    if (!tarjeta) continue;
    tarjeta.addEventListener('click', accion);
    tarjeta.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        accion();
      }
    });
  }

  const iniciarExamen = $('iniciarExamen');
  if (iniciarExamen) {
    iniciarExamen.addEventListener('click', () => irAlTest({ origen: 'examenes' }));
    iniciarExamen.disabled = false;
  }

  // 4. ── Eventos del modal de ajustes ──────────────────────────────
  $('btnAjustes')?.addEventListener('click', abrirModalAjustes);
  $('modalClose')?.addEventListener('click', () => cerrarModal('modalAjustes'));
  $('btnCancelar')?.addEventListener('click', () => cerrarModal('modalAjustes'));

  $('btnGuardar')?.addEventListener('click', () => {
    perfilPendiente.nombre = dom.inputNombre()?.value.trim() || perfil.nombre;
    perfilPendiente.correo = dom.inputCorreo()?.value.trim() || perfil.correo;
    perfilPendiente.universidad = dom.inputUniversidad()?.value || perfil.universidad;

    const areaVal = dom.inputArea()?.value || '';
    if (areaVal) {
      const [aCode, ...aNomParts] = areaVal.split('|');
      perfilPendiente.area = aCode;
      perfilPendiente.areaName = aNomParts.join('|') || aCode;
    }
    confirmarCambios();
  });

  $('btnConfirmCancel')?.addEventListener('click', () => {
    cerrarModal('modalConfirm');
    abrirModal('modalAjustes');
  });
  $('btnConfirmOk')?.addEventListener('click', guardarPerfil);

  // Cambiar universidad → poblar áreas
  dom.inputUniversidad()?.addEventListener('change', e => {
    perfilPendiente.universidad = e.target.value;
    poblarAreasEnModal(e.target.value);
    // Reset área
    perfilPendiente.area = undefined;
    perfilPendiente.areaName = undefined;
    const areaSel = dom.inputArea();
    if (areaSel) areaSel.value = '';
  });

  // Cambiar área
  dom.inputArea()?.addEventListener('change', e => {
    const val = e.target.value;
    if (val) {
      const [code, ...nomParts] = val.split('|');
      perfilPendiente.area = code;
      perfilPendiente.areaName = nomParts.join('|') || code;
    }
  });

  // Galería
  $('btnOpenGallery')?.addEventListener('click', () => abrirModal('modalGallery'));
  $('modalGalleryClose')?.addEventListener('click', () => cerrarModal('modalGallery'));
  dom.modalGallery()?.addEventListener('click', e => {
    if (e.target === dom.modalGallery()) cerrarModal('modalGallery');
  });

  $('btnRemovePhoto')?.addEventListener('click', () => {
    perfilPendiente.profileImage = null;
    sincronizarPreviewFoto(null);
  });

  // Cambiar universidad/área desde el panel inferior
  $('btnCambiarUni')?.addEventListener('click', abrirModalAjustes);
  $('btnCambiarArea')?.addEventListener('click', abrirModalAjustes);

  // Cerrar modales al clic fuera
  $('modalAjustes')?.addEventListener('click', e => {
    if (e.target === $('modalAjustes')) cerrarModal('modalAjustes');
  });
  $('modalConfirm')?.addEventListener('click', e => {
    if (e.target === $('modalConfirm')) { cerrarModal('modalConfirm'); abrirModal('modalAjustes'); }
  });

  // Escape cierra todo
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { cerrarModal('modalAjustes'); cerrarModal('modalConfirm'); cerrarModal('modalGallery'); }
  });

  document.body.style.visibility = 'visible';
});
