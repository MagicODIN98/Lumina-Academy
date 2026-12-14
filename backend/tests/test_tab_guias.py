# tests/test_tab_guias.py — pestaña «Guías» de creador_dataset
# Este entorno puede no tener tkinter, así que se prueba con un tkinter SIMULADO: la lógica y los
# callbacks se ejecutan de verdad; el dibujo real de la ventana sólo se puede ver abriéndola.
import importlib.util, os, shutil, sys, tempfile, time, types, unittest

# ── tkinter simulado ──────────────────────────────────────────────────
class Var:
    def __init__(self, master=None, value=""): self._v = value
    def get(self): return self._v
    def set(self, v): self._v = v

class W:
    def __init__(self, *a, **k): self.opts, self.content, self.cmds = dict(k), "", {}
    def configure(self, **k): self.opts.update(k)
    config = configure
    def __getitem__(self, k): return self.opts.get(k)
    def __setitem__(self, k, v): self.opts[k] = v
    def pack(self, *a, **k): return self
    def grid(self, *a, **k): return self
    def columnconfigure(self, *a, **k): pass
    def bind(self, evento, fn): self.cmds[evento] = fn
    def title(self, *a): pass
    def geometry(self, *a): pass
    # Text
    def insert(self, idx, texto, *a, **k): self.content += texto
    def see(self, *a): pass
    def get(self, *a): return self.content

class Tabla(W):
    def __init__(self, *a, **k): super().__init__(*a, **k); self.filas, self.sel = {}, ()
    def heading(self, *a, **k): pass
    def column(self, *a, **k): pass
    def insert(self, parent, idx, iid=None, values=()): self.filas[iid] = values
    def delete(self, iid): self.filas.pop(iid, None)
    def get_children(self): return list(self.filas)
    def selection(self): return self.sel

class Raiz(W):
    def __init__(self): super().__init__(); self.pendientes = []
    def after(self, ms, fn): self.pendientes.append(fn)

class Cuaderno(W):
    def add(self, tab, text=""): self.opts.setdefault("tabs", []).append(text)

def tk_simulado():
    tk = types.ModuleType("tkinter")
    for n in ("Frame", "Label", "Entry", "Button", "LabelFrame", "Text", "Toplevel", "Canvas"):
        setattr(tk, n, W)
    tk.StringVar = tk.IntVar = tk.BooleanVar = Var
    ttk = types.ModuleType("tkinter.ttk")
    ttk.Combobox, ttk.Progressbar, ttk.Notebook, ttk.Treeview, ttk.Scrollbar = W, W, Cuaderno, Tabla, W
    mb = types.ModuleType("tkinter.messagebox"); mb.llamadas = []
    mb.showerror = lambda t, m: mb.llamadas.append(("error", m))
    mb.showinfo = lambda t, m: mb.llamadas.append(("info", m))
    mb.askyesno = lambda t, m: True
    fd = types.ModuleType("tkinter.filedialog")
    fd.askopenfilename = lambda **k: "/ruta/guia.pdf"; fd.askdirectory = lambda **k: "/ruta/imgs"
    tk.ttk, tk.messagebox, tk.filedialog = ttk, mb, fd
    return {"tkinter": tk, "tkinter.ttk": ttk, "tkinter.messagebox": mb, "tkinter.filedialog": fd}


def importar_tab():
    guardados = {k: sys.modules.get(k) for k in ("tkinter", "tkinter.ttk", "tkinter.messagebox", "tkinter.filedialog")}
    sys.modules.update(tk_simulado())
    try:
        ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "modeloIA", "red_neuronal", "tab_guias.py")
        spec = importlib.util.spec_from_file_location("tab_guias_prueba", ruta)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in guardados.items():
            if v is None: sys.modules.pop(k, None)
            else: sys.modules[k] = v

from tests.test_guias import MockIA, PAGINAS, crear_pdf


class TestTabGuias(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tab = importar_tab()
        cls.mb = cls.tab.messagebox

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.orig_dir, self.orig_completar = self.tab.guias.GUIAS_DIR, self.tab.llm.completar
        self.tab.guias.GUIAS_DIR = os.path.join(self.tmp, "guias"); self.tab.guias._CACHE.clear()
        self.mock = MockIA(); self.tab.llm.completar = self.mock
        self.pdf = os.path.join(self.tmp, "guia.pdf"); crear_pdf(self.pdf, PAGINAS)
        self.mb.llamadas.clear()
        self.raiz, self.cuaderno = Raiz(), Cuaderno()
        self.ui = self.tab.crear_tab_guias(self.cuaderno, self.raiz)

    def tearDown(self):
        self.tab.guias.GUIAS_DIR, self.tab.llm.completar = self.orig_dir, self.orig_completar
        self.tab.guias._CACHE.clear(); shutil.rmtree(self.tmp, ignore_errors=True)

    def esperar_fin(self, seg=20):
        t0 = time.time()
        while self.ui["estado"]["trabajo"] is not None and time.time() - t0 < seg:
            self.ui["atender_cola"](); time.sleep(0.02)
        self.ui["atender_cola"]()
        self.assertIsNone(self.ui["estado"]["trabajo"], "el trabajo no terminó")

    def llenar(self, **kw):
        v = self.ui["variables"]
        v["archivo"].set(kw.get("archivo", self.pdf)); v["uni"].set("UNAM"); v["area"].set(self.tab.areas_de("UNAM")[0])
        v["anio"].set(kw.get("anio", "2026")); v["rangos"].set(kw.get("rangos", ""))

    # ── lógica ───────────────────────────────────────────────────────
    def test_listas_de_universidades_y_areas(self):
        self.assertIn("UNAM", self.tab.universidades())
        self.assertTrue(self.tab.areas_de("UNAM")[0].startswith("Area 1"))
        self.assertEqual(self.tab.areas_de("Inventada"), [])

    def test_validar_parametros(self):
        v = self.tab.validar_parametros
        self.assertIn("Elige el archivo", v("", "UNAM", "", "2026")[1])
        self.assertIn("No existe", v("/no/existe.pdf", "UNAM", "", "2026")[1])
        self.assertIn("universidad", v(self.pdf, "", "", "2026")[1])
        self.assertIn("número", v(self.pdf, "UNAM", "", "dos mil")[1])
        self.assertIn("no parece válido", v(self.pdf, "UNAM", "", "1850")[1])
        p, err = v(self.pdf, " UNAM ", "", "2026")
        self.assertIsNone(err); self.assertEqual((p["universidad"], p["area"], p["anio"]), ("UNAM", None, 2026))

    def test_modelo_sugerido(self):
        os.environ["LOCAL_LLM_MODEL"] = "gemma4:12b"
        try:
            self.assertEqual(self.tab.modelo_sugerido("local"), "gemma4:12b")
            self.assertEqual(self.tab.modelo_sugerido("groq"), "")
        finally:
            os.environ.pop("LOCAL_LLM_MODEL", None)

    # ── ventana ──────────────────────────────────────────────────────
    def test_la_pestana_se_agrega(self):
        self.assertIn("  📚 Guías  ", self.cuaderno.opts["tabs"])
        self.assertEqual(self.ui["tabla"].get_children(), [])
        self.assertEqual(self.ui["variables"]["vision"].get(), "auto")
        self.assertTrue(self.ui["variables"]["area"].get().startswith("Area 1"))   # área por defecto de la universidad

    def test_procesar_guia_completo(self):
        self.llenar()
        self.ui["iniciar"]()
        self.assertIsNotNone(self.ui["estado"]["trabajo"])
        self.assertEqual(self.ui["estado"]["trabajo"].params["area"], self.tab.areas_de("UNAM")[0])
        self.esperar_fin()
        log = self.ui["log"].content
        self.assertIn("✓ Guía oficial UNAM", log)
        self.assertIn("rangos", log)                                   # avisos de materias que no encontró
        self.assertEqual(self.ui["lbl_estado"].opts["text"], "Listo")
        self.assertEqual(list(self.ui["tabla"].filas), ["unam-area-1-2026"])
        fila = self.ui["tabla"].filas["unam-area-1-2026"]
        self.assertEqual((fila[1], fila[2], fila[3]), (2026, 2, 4))      # año, 2 materias, 4 temas

    def test_error_se_muestra_y_libera_la_ventana(self):
        self.llenar(rangos="Cocina=1-2")
        self.ui["iniciar"]()
        self.esperar_fin()
        self.assertIn("✗", self.ui["log"].content)
        self.assertEqual(self.mb.llamadas[-1][0], "error")
        self.assertIn("no es una materia", self.mb.llamadas[-1][1])
        self.assertEqual(self.ui["tabla"].get_children(), [])

    def test_validacion_antes_de_empezar(self):
        self.llenar(archivo="")
        self.ui["iniciar"]()
        self.assertIsNone(self.ui["estado"]["trabajo"])
        self.assertIn("Elige el archivo", self.mb.llamadas[-1][1])

    def test_no_se_lanzan_dos_a_la_vez(self):
        self.llenar()
        self.ui["iniciar"](); primero = self.ui["estado"]["trabajo"]
        self.ui["iniciar"]()
        self.assertIs(self.ui["estado"]["trabajo"], primero)
        self.esperar_fin()

    def test_cancelar(self):
        self.llenar()
        original = self.tab.llm.completar
        def lenta(*a, **k):
            time.sleep(0.3); return original(*a, **k)
        self.tab.llm.completar = lenta
        self.ui["iniciar"](); self.ui["cancelar"]()
        self.assertIn("Cancelando", self.ui["lbl_estado"].opts["text"])
        self.esperar_fin()
        self.assertEqual(self.ui["lbl_estado"].opts["text"], "Cancelado")
        self.assertIn("continúa donde se quedó", self.ui["log"].content)
        self.assertEqual(self.ui["tabla"].get_children(), [])

    def test_ver_temario_y_eliminar(self):
        self.llenar(); self.ui["iniciar"](); self.esperar_fin()
        txt = self.tab.texto_temario("unam-area-1-2026")
        self.assertIn("■ Matemáticas", txt); self.assertIn("Productos notables  (págs. 3–4)", txt)
        self.assertIn("· Binomio al cuadrado", txt)
        self.ui["tabla"].sel = ()                                         # sin selección
        self.ui["eliminar"](); self.assertEqual(self.mb.llamadas[-1][0], "info")
        self.ui["tabla"].sel = ("unam-area-1-2026",)
        self.ui["ver_temario"]()                                           # abre la ventana sin errores
        self.ui["eliminar"]()                                              # askyesno → True
        self.assertEqual(self.ui["tabla"].get_children(), [])
        self.assertEqual(self.tab.filas_guias(), [])


if __name__ == "__main__":
    unittest.main()