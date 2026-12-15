"""
tab_guias.py — Pestaña «📚 Guías oficiales» de creador_dataset.py

Carga las guías de estudio de las universidades (PDF, TXT/MD o una carpeta con imágenes de sus
páginas) y las convierte en la base de conocimiento que usa el Modo Tutor
(modeloIA/conocimiento/guias/). El trabajo pesado está en backend/ingesta_guias.py; aquí sólo
está la ventana y un pequeño controlador sin interfaz (Trabajo) que corre la ingesta en un hilo.

Se engancha desde creador_dataset.py con:
    from tab_guias import crear_tab_guias
    crear_tab_guias(notebook, root)
"""

import datetime
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# Esta carpeta es modeloIA/red_neuronal: la raíz del proyecto está dos niveles arriba.
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from backend import guias, ingesta_guias, llm          # noqa: E402
from backend.reglas_examen import REGLAS               # noqa: E402


# ═════════════════════════════════════════════════════════════════════
# Lógica sin interfaz
# ═════════════════════════════════════════════════════════════════════
def universidades() -> list:
    return sorted(REGLAS)


def areas_de(universidad: str) -> list:
    return list(REGLAS.get(universidad, {}))


def modelo_sugerido(proveedor: str) -> str:
    """Vacío = el backend usa el primer modelo instalado (local) o el modelo por defecto (nube)."""
    return os.environ.get("LOCAL_LLM_MODEL", "").strip() if proveedor == "local" else ""


def filas_guias() -> list:
    """Una fila por guía cargada: (id, título, año, materias, temas, fragmentos)."""
    filas = []
    for g in guias.listar_guias():
        r = guias.resumen(g)
        filas.append((r["id"], r["titulo"], r["anio"] or "", len(r["materias"]),
                      sum(m["temas"] for m in r["materias"]), r["fragmentos"]))
    return filas


def texto_temario(guia_id: str) -> str:
    g = guias.cargar_guia(guia_id)
    if not g:
        return "No se pudo leer la guía."
    r = guias.resumen(g)
    lineas = [r["titulo"], f"{r['paginas'] or '?'} páginas del PDF · {r['fragmentos']} fragmentos", ""]
    for bloque in g.get("materias", []):
        lineas.append(f"■ {bloque['materia']}")
        for t in bloque.get("temas", []):
            pag = t["pag_ini"] if t["pag_ini"] == t["pag_fin"] else f"{t['pag_ini']}–{t['pag_fin']}"
            lineas.append(f"   {t['id']}  {t['titulo']}  (págs. {pag})")
            for p in t.get("puntos", []):
                lineas.append(f"        · {p}")
        lineas.append("")
    return "\n".join(lineas)


def validar_parametros(archivo: str, universidad: str, area: str, anio: str) -> tuple:
    """Devuelve (parámetros_limpios, None) o (None, mensaje_de_error)."""
    archivo = (archivo or "").strip()
    if not archivo:
        return None, "Elige el archivo (PDF, TXT/MD) o la carpeta de imágenes de la guía."
    if not os.path.exists(archivo):
        return None, f"No existe: {archivo}"
    if not (universidad or "").strip():
        return None, "Elige la universidad."
    try:
        anio_n = int(str(anio).strip())
    except ValueError:
        return None, "El año debe ser un número (por ejemplo 2026)."
    if not 2000 <= anio_n <= 2100:
        return None, "El año no parece válido."
    return {"ruta": archivo, "universidad": universidad.strip(), "area": (area or "").strip() or None,
            "anio": anio_n}, None


class Trabajo:
    """Corre la ingesta en un hilo y avisa por una cola (la ventana la lee desde su propio hilo)."""

    def __init__(self, params: dict, cola: "queue.Queue"):
        self.params, self.cola = params, cola
        self.cancelado = threading.Event()
        self.hilo = threading.Thread(target=self._correr, daemon=True)

    def iniciar(self):
        self.hilo.start()

    def cancelar(self):
        self.cancelado.set()

    def _correr(self):
        def cb(fase, hecho, total, detalle=""):
            self.cola.put(("progreso", fase, hecho, total, detalle))
        try:
            r = ingesta_guias.ingerir_guia(progreso_cb=cb, cancelar=self.cancelado.is_set, **self.params)
            self.cola.put(("fin", r))
        except ingesta_guias.IngestaCancelada:
            self.cola.put(("cancelado",))
        except (ingesta_guias.IngestaError, llm.LLMError) as e:
            self.cola.put(("error", str(e)))
        except Exception as e:                                   # nunca dejar la ventana esperando
            self.cola.put(("error", f"Error inesperado: {type(e).__name__}: {e}"))


# ═════════════════════════════════════════════════════════════════════
# Ventana
# ═════════════════════════════════════════════════════════════════════
def crear_tab_guias(notebook, root) -> dict:
    """Agrega la pestaña al notebook. Devuelve funciones útiles (para pruebas)."""
    tab = tk.Frame(notebook)
    notebook.add(tab, text="  📚 Guías  ")

    v_archivo = tk.StringVar()
    v_uni = tk.StringVar(value="UNAM" if "UNAM" in REGLAS else (universidades() or [""])[0])
    v_area = tk.StringVar()
    v_anio = tk.StringVar(value=str(datetime.date.today().year))
    v_prov = tk.StringVar(value="local")
    v_modelo = tk.StringVar(value=modelo_sugerido("local"))
    v_vision = tk.StringVar(value="auto")
    v_rangos = tk.StringVar()
    estado = {"trabajo": None, "cola": queue.Queue()}

    # ── Cargar una guía ──────────────────────────────────────────────
    caja = tk.LabelFrame(tab, text=" Cargar una guía ", padx=10, pady=8)
    caja.pack(fill="x", padx=12, pady=(10, 6))
    caja.columnconfigure(1, weight=1)

    tk.Label(caja, text="Archivo:").grid(row=0, column=0, sticky="w", pady=2)
    tk.Entry(caja, textvariable=v_archivo).grid(row=0, column=1, sticky="ew", padx=6)
    botones_archivo = tk.Frame(caja)
    botones_archivo.grid(row=0, column=2, sticky="e")

    def elegir_archivo():
        ruta = filedialog.askopenfilename(
            title="Guía oficial", filetypes=[("Guías", "*.pdf *.txt *.md *.jpg *.jpeg *.png *.webp"), ("Todos", "*.*")])
        if ruta:
            v_archivo.set(ruta)

    def elegir_carpeta():
        ruta = filedialog.askdirectory(title="Carpeta con las imágenes de las páginas")
        if ruta:
            v_archivo.set(ruta)

    tk.Button(botones_archivo, text="Archivo…", command=elegir_archivo).pack(side="left", padx=2)
    tk.Button(botones_archivo, text="Carpeta de imágenes…", command=elegir_carpeta).pack(side="left", padx=2)

    tk.Label(caja, text="Universidad:").grid(row=1, column=0, sticky="w", pady=2)
    cb_uni = ttk.Combobox(caja, textvariable=v_uni, values=universidades(), state="readonly")
    cb_uni.grid(row=1, column=1, sticky="ew", padx=6)

    tk.Label(caja, text="Área:").grid(row=2, column=0, sticky="w", pady=2)
    cb_area = ttk.Combobox(caja, textvariable=v_area, state="readonly")
    cb_area.grid(row=2, column=1, sticky="ew", padx=6)

    def al_cambiar_universidad(_evento=None):
        areas = areas_de(v_uni.get())
        cb_area.configure(values=areas)
        v_area.set(areas[0] if areas else "")

    cb_uni.bind("<<ComboboxSelected>>", al_cambiar_universidad)

    tk.Label(caja, text="Año de la guía:").grid(row=3, column=0, sticky="w", pady=2)
    tk.Entry(caja, textvariable=v_anio, width=8).grid(row=3, column=1, sticky="w", padx=6)

    tk.Label(caja, text="IA que la lee:").grid(row=4, column=0, sticky="w", pady=2)
    fila_ia = tk.Frame(caja)
    fila_ia.grid(row=4, column=1, columnspan=2, sticky="ew", padx=6)
    cb_prov = ttk.Combobox(fila_ia, textvariable=v_prov, values=sorted(llm.PROVEEDORES), state="readonly", width=11)
    cb_prov.pack(side="left")
    tk.Label(fila_ia, text="  Modelo:").pack(side="left")
    tk.Entry(fila_ia, textvariable=v_modelo, width=22).pack(side="left", padx=4)
    tk.Label(fila_ia, text="(vacío = el primero instalado)", fg="gray").pack(side="left")

    cb_prov.bind("<<ComboboxSelected>>", lambda _e=None: v_modelo.set(modelo_sugerido(v_prov.get())))

    tk.Label(caja, text="Páginas escaneadas:").grid(row=5, column=0, sticky="w", pady=2)
    fila_v = tk.Frame(caja)
    fila_v.grid(row=5, column=1, columnspan=2, sticky="ew", padx=6)
    ttk.Combobox(fila_v, textvariable=v_vision, values=["auto", "siempre", "nunca"], state="readonly",
                 width=9).pack(side="left")
    tk.Label(fila_v, fg="gray",
             text="  auto = lee con visión sólo las páginas sin texto (necesita un modelo con visión, ej. gemma4)"
             ).pack(side="left")

    tk.Label(caja, text="Rangos (opcional):").grid(row=6, column=0, sticky="w", pady=2)
    tk.Entry(caja, textvariable=v_rangos).grid(row=6, column=1, columnspan=2, sticky="ew", padx=6)
    tk.Label(caja, fg="gray", justify="left",
             text="Si no detecta las materias, indícalas con páginas del PDF. Ej.: Matemáticas=12-60, Física=61-110"
             ).grid(row=7, column=1, columnspan=2, sticky="w", padx=6)

    fila_btn = tk.Frame(caja)
    fila_btn.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(8, 0))
    btn_iniciar = tk.Button(fila_btn, text="▶ Procesar guía")
    btn_iniciar.pack(side="left")
    btn_cancelar = tk.Button(fila_btn, text="■ Cancelar", state="disabled")
    btn_cancelar.pack(side="left", padx=6)
    lbl_estado = tk.Label(fila_btn, text="", fg="gray", anchor="w")
    lbl_estado.pack(side="left", padx=8, fill="x", expand=True)
    barra = ttk.Progressbar(caja, mode="determinate", maximum=100)
    barra.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(6, 0))

    log = tk.Text(tab, height=6, wrap="word", state="disabled")
    log.pack(fill="x", padx=12, pady=(0, 6))

    def escribir_log(texto):
        log.configure(state="normal")
        log.insert("end", texto + "\n")
        log.see("end")
        log.configure(state="disabled")

    # ── Guías cargadas ───────────────────────────────────────────────
    caja_l = tk.LabelFrame(tab, text=" Guías cargadas ", padx=10, pady=8)
    caja_l.pack(fill="both", expand=True, padx=12, pady=(0, 10))
    columnas = ("titulo", "anio", "materias", "temas", "fragmentos")
    tabla = ttk.Treeview(caja_l, columns=columnas, show="headings", height=5, selectmode="browse")
    for col, texto, ancho in (("titulo", "Guía", 330), ("anio", "Año", 60), ("materias", "Materias", 70),
                              ("temas", "Temas", 60), ("fragmentos", "Fragmentos", 80)):
        tabla.heading(col, text=texto)
        tabla.column(col, width=ancho, anchor="w" if col == "titulo" else "center")
    tabla.pack(fill="both", expand=True)
    fila_l = tk.Frame(caja_l)
    fila_l.pack(fill="x", pady=(6, 0))

    def actualizar_lista():
        for item in tabla.get_children():
            tabla.delete(item)
        for fila in filas_guias():
            tabla.insert("", "end", iid=fila[0], values=fila[1:])

    def guia_elegida():
        sel = tabla.selection()
        if not sel:
            messagebox.showinfo("Guías", "Selecciona una guía de la lista.")
            return None
        return sel[0]

    def ver_temario():
        gid = guia_elegida()
        if not gid:
            return
        ventana = tk.Toplevel(root)
        ventana.title("Temario de la guía")
        ventana.geometry("620x520")
        txt = tk.Text(ventana, wrap="word")
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", texto_temario(gid))
        txt.configure(state="disabled")

    def eliminar():
        gid = guia_elegida()
        if gid and messagebox.askyesno("Eliminar guía", f"¿Eliminar «{gid}»?\nEl tutor dejará de usarla."):
            guias.eliminar_guia(gid)
            actualizar_lista()

    tk.Button(fila_l, text="Ver temario", command=ver_temario).pack(side="left")
    tk.Button(fila_l, text="Eliminar", command=eliminar).pack(side="left", padx=6)
    tk.Button(fila_l, text="↻ Actualizar", command=actualizar_lista).pack(side="left")

    # ── Procesar ─────────────────────────────────────────────────────
    def fijar_ocupado(ocupado: bool):
        btn_iniciar.configure(state="disabled" if ocupado else "normal")
        btn_cancelar.configure(state="normal" if ocupado else "disabled")

    def iniciar():
        if estado["trabajo"] is not None:
            return
        params, error = validar_parametros(v_archivo.get(), v_uni.get(), v_area.get(), v_anio.get())
        if error:
            messagebox.showerror("Guía", error)
            return
        params.update(proveedor=v_prov.get(), modelo=v_modelo.get().strip() or None,
                      rangos=v_rangos.get().strip(), vision=v_vision.get())
        estado["cola"] = queue.Queue()
        estado["trabajo"] = Trabajo(params, estado["cola"])
        estado["trabajo"].iniciar()
        fijar_ocupado(True)
        barra["value"] = 0
        escribir_log(f"— Procesando {os.path.basename(params['ruta'].rstrip('/'))} con "
                     f"{params['proveedor']}{' / ' + params['modelo'] if params['modelo'] else ''} —")

    def cancelar():
        if estado["trabajo"] is not None:
            estado["trabajo"].cancelar()
            lbl_estado.configure(text="Cancelando… (termina el paso en curso)")

    def terminar():
        estado["trabajo"] = None
        fijar_ocupado(False)

    def atender_cola():
        """Se ejecuta en el hilo de la ventana: aplica lo que el hilo de trabajo fue avisando."""
        try:
            while True:
                msg = estado["cola"].get_nowait()
                tipo = msg[0]
                if tipo == "progreso":
                    _, fase, hecho, total, detalle = msg
                    lbl_estado.configure(text=f"{fase}: {hecho}/{total} {detalle}")
                    barra["value"] = 100 * hecho / total if total else 0
                elif tipo == "fin":
                    r = msg[1]
                    g = r["guia"]
                    escribir_log(f"✓ {g['titulo']}: {len(g['materias'])} materias, "
                                 f"{sum(m['temas'] for m in g['materias'])} temas, {g['fragmentos']} fragmentos")
                    for aviso in r["avisos"]:
                        escribir_log("  ⚠ " + aviso)
                    lbl_estado.configure(text="Listo")
                    barra["value"] = 100
                    actualizar_lista()
                    terminar()
                elif tipo == "cancelado":
                    escribir_log("Cancelado. Si la vuelves a procesar con los mismos datos, continúa donde se quedó.")
                    lbl_estado.configure(text="Cancelado")
                    terminar()
                elif tipo == "error":
                    escribir_log("✗ " + msg[1])
                    lbl_estado.configure(text="Error")
                    terminar()
                    messagebox.showerror("Guía", msg[1])
        except queue.Empty:
            pass
        root.after(200, atender_cola)

    btn_iniciar.configure(command=iniciar)
    btn_cancelar.configure(command=cancelar)

    al_cambiar_universidad()
    actualizar_lista()
    root.after(200, atender_cola)
    return {"iniciar": iniciar, "cancelar": cancelar, "atender_cola": atender_cola,
            "actualizar_lista": actualizar_lista, "ver_temario": ver_temario, "eliminar": eliminar,
            "variables": {"archivo": v_archivo, "uni": v_uni, "area": v_area, "anio": v_anio, "prov": v_prov,
                          "modelo": v_modelo, "vision": v_vision, "rangos": v_rangos},
            "estado": estado, "tabla": tabla, "barra": barra, "lbl_estado": lbl_estado, "log": log}