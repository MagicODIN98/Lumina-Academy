(() => {
  const formulario = document.getElementById('formBuscarTemas');
  const buscador = document.getElementById('buscarTemas');
  const listado = document.getElementById('temaList');
  const seccion = document.getElementById('mis-temas');
  const estado = document.getElementById('temaSearchStatus');
  const sugerencias = document.getElementById('temaSugerencias');
  const titulo = document.getElementById('temaSugerenciasTitulo');
  const coincidencias = document.getElementById('temaCoincidencias');
  const sinSugerencias = document.getElementById('temaSugerenciasVacias');

  // Materias de la guía de UNAM y temas del banco y del temario de Lumina.
  // Las palabras adicionales ayudan a encontrar un tema por un concepto relacionado.
  const catalogo = [
    ['Matemáticas', 'mate aritmética', [
      ['Álgebra', 'ecuaciones polinomios factorización'],
      ['Funciones', 'gráficas parábola'],
      ['Geometría', 'figuras áreas perímetros triángulos'],
      ['Trigonometría', 'seno coseno tangente ángulos'],
      ['Probabilidad y estadística', 'eventos promedio'],
    ]],
    ['Física', 'fisico ciencias', [
      ['Cinemática', 'velocidad aceleración trayectoria'],
      ['Dinámica', 'newton fuerzas masa'],
      ['Movimiento armónico', 'oscilaciones resorte péndulo'],
      ['Trabajo y energía', 'potencia cinética potencial'],
    ]],
    ['Español', 'lenguaje lengua', [
      ['Ortografía', 'acentos tildes reglas'],
      ['Análisis de texto', 'lectura comprensión idea principal'],
      ['Redacción y ortografía', 'escritura puntuación'],
      ['Sinónimos y antónimos', 'vocabulario significado opuesto'],
    ]],
    ['Química', 'ciencias átomos enlaces reacciones', []],
    ['Biología', 'ciencias seres vivos', [
      ['Genética y Biología Celular', 'adn herencia mitosis células'],
      ['Estructuras celulares', 'organelos membrana núcleo'],
      ['Ecología', 'ecosistemas ambiente'],
    ]],
    ['Literatura', 'lectura obras', [
      ['Poesía', 'versos rima poemas'],
      ['Narrativa', 'cuento novela narrador'],
      ['Corrientes literarias', 'realismo movimientos'],
    ]],
    ['Historia de México', 'historia mexicana', [
      ['Independencia', 'hidalgo insurgentes'],
      ['Revolución mexicana', 'madero revolucion'],
      ['Porfiriato', 'porfirio diaz'],
    ]],
    ['Historia universal', 'historia mundial', [
      ['Guerra fría', 'bloques capitalismo socialismo'],
      ['Imperialismo', 'colonialismo'],
      ['Globalización', 'economía mundo'],
    ]],
    ['Geografía', 'mapas territorio regiones', []],
  ];

  const normalizar = texto => texto.toLocaleLowerCase('es-MX').normalize('NFD').replace(/\p{Diacritic}/gu, '');
  const separar = texto => texto.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const temasCatalogo = catalogo.flatMap(([materia, sinonimos, temas]) => [
    { nombre: materia, materia: '', palabras: sinonimos },
    ...temas.map(([nombre, palabras]) => ({
      nombre,
      materia,
      palabras: `${materia} ${sinonimos} ${palabras}`,
    })),
  ]);

  function coincideCon(palabras, texto) {
    const partes = separar(texto);
    return palabras.every(palabra => palabra.length < 3
      ? partes.some(parte => parte.startsWith(palabra))
      : texto.includes(palabra));
  }

  function prioridad(palabras, tema) {
    const texto = normalizar(tema.nombre);
    if (texto === palabras.join(' ')) return 0;
    if (separar(texto).some(parte => parte.startsWith(palabras[0])) && coincideCon(palabras, texto)) return 1;
    if (coincideCon(palabras, texto)) return 2;
    if (coincideCon(palabras, texto + ' ' + normalizar(tema.palabras))) return 3;
    return Infinity;
  }

  function actualizarBusqueda() {
    const palabras = separar(normalizar(buscador.value));
    const entradas = new Map(temasCatalogo.map(tema => [normalizar(tema.nombre), tema]));
    let coincidenciasLocales = 0;

    for (const tema of listado.querySelectorAll('.tema-item')) {
      const nombre = tema.querySelector('.tema-name').textContent.trim();
      const clave = normalizar(nombre);
      if (!entradas.has(clave)) entradas.set(clave, { nombre, materia: '', palabras: '' });
      tema.hidden = !coincideCon(palabras, clave);
      if (!tema.hidden) coincidenciasLocales++;
    }

    const resultados = palabras.length ? [...entradas.values()]
      .map(tema => ({ tema, orden: prioridad(palabras, tema) }))
      .filter(({ orden }) => Number.isFinite(orden))
      .sort((a, b) => a.orden - b.orden || Number(Boolean(a.tema.materia)) - Number(Boolean(b.tema.materia)))
      .slice(0, 10) : [];

    const opciones = document.createDocumentFragment();
    for (const { tema } of resultados) {
      const enlace = document.createElement('a');
      enlace.href = 'tutor.html?' + new URLSearchParams({ tema: tema.nombre });
      enlace.textContent = tema.nombre;
      if (tema.materia) {
        const categoria = document.createElement('small');
        categoria.textContent = ' · ' + tema.materia;
        enlace.append(categoria);
      }
      const opcion = document.createElement('li');
      opcion.append(enlace);
      opciones.append(opcion);
    }

    coincidencias.replaceChildren(opciones);
    sinSugerencias.hidden = resultados.length > 0;
    titulo.hidden = resultados.length === 0;
    estado.hidden = palabras.length === 0 || coincidenciasLocales > 0;
    estado.textContent = estado.hidden ? '' : 'No encontramos coincidencias en Mis temas.';
    sugerencias.hidden = palabras.length === 0 || !formulario.contains(document.activeElement);

    return coincidenciasLocales;
  }

  buscador.placeholder = 'Buscar materias y temas';
  buscador.setAttribute('aria-label', 'Buscar materias y temas');
  buscador.addEventListener('input', actualizarBusqueda);
  buscador.addEventListener('focus', actualizarBusqueda);
  new MutationObserver(actualizarBusqueda).observe(listado, { childList: true });

  formulario.addEventListener('submit', event => {
    event.preventDefault();
    const coincidenciasLocales = actualizarBusqueda();
    const primeraSugerencia = coincidencias.querySelector('a');
    if (!coincidenciasLocales && primeraSugerencia) {
      sugerencias.hidden = false;
      primeraSugerencia.focus();
      return;
    }
    sugerencias.hidden = true;
    seccion.focus();
  });

  formulario.addEventListener('focusout', event => {
    if (!formulario.contains(event.relatedTarget)) sugerencias.hidden = true;
  });

  formulario.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !sugerencias.hidden) {
      event.preventDefault();
      buscador.focus();
      sugerencias.hidden = true;
      return;
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;

    if (sugerencias.hidden && event.target === buscador) actualizarBusqueda();
    if (sugerencias.hidden) return;
    const enlaces = [...coincidencias.querySelectorAll('a')];
    if (!enlaces.length) return;

    event.preventDefault();
    const actual = enlaces.indexOf(document.activeElement);
    const siguiente = event.key === 'ArrowDown'
      ? (actual + 1) % enlaces.length
      : actual < 1 ? enlaces.length - 1 : actual - 1;
    enlaces[siguiente].focus();
  });

  actualizarBusqueda();
})();
