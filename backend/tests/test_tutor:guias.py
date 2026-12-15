# tests/test_tutor_guias.py — el tutor usando guías oficiales (fuente "guia" / "auto" / "libre")
# Ejecutar desde la raíz:  python -m unittest tests.test_tutor_guias -v
import os, shutil, tempfile, threading, unittest
from http.server import HTTPServer

from fastapi.testclient import TestClient

from tests.test_guias import MockIA, PAGINAS, crear_pdf
from tests.test_tutor import FakeIA

AREA1 = "Area 1: Ciencias Físico-Matemáticas y de las Ingenierías"


class TestTutorConGuia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeIA)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        os.environ["LOCAL_LLM_URL"] = f"http://127.0.0.1:{cls.server.server_address[1]}"
        os.environ["LOCAL_LLM_FORMATO"] = "ollama"
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "LOCAL_LLM_MODEL", "LOCAL_LLM_THINK"):
            os.environ.pop(k, None)
        from backend import guias, ingesta_guias, llm, tutor
        from backend.api import app
        cls.guias, cls.ing, cls.llm, cls.tutor = guias, ingesta_guias, llm, tutor
        cls.c = TestClient(app)
        cls.real_completar = staticmethod(llm.completar)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.orig_dir, self.orig_cache = self.guias.GUIAS_DIR, self.tutor.CACHE_DIR
        self.guias.GUIAS_DIR = os.path.join(self.tmp, "guias")
        self.tutor.CACHE_DIR = os.path.join(self.tmp, "cache")
        self.guias._CACHE.clear()
        self.tutor._LLAMADAS.clear()
        FakeIA.registro.clear(); FakeIA.modo_leccion = "ok"; FakeIA.modo_ollama = "normal"
        # 1) ingerir una guía con una IA simulada…
        self.llm.completar = MockIA()
        pdf = os.path.join(self.tmp, "guia.pdf"); crear_pdf(pdf, PAGINAS)
        self.ing.ingerir_guia(pdf, "UNAM", "FM", 2026)
        # 2) …y volver a la capa real (que habla con el Ollama falso) para el tutor
        self.llm.completar = self.real_completar

    def tearDown(self):
        self.guias.GUIAS_DIR, self.tutor.CACHE_DIR = self.orig_dir, self.orig_cache
        self.guias._CACHE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    BASE = {"universidad": "UNAM", "area": "FM", "proveedor": "local"}
    def post(self, ruta, **kw): return self.c.post(ruta, json={**self.BASE, **kw})
    def llamadas_ia(self): return [r for r in FakeIA.registro if r[0] == "/api/chat"]
    def prompt(self, i=-1): return self.llamadas_ia()[i][2]["messages"][-1]["content"]
    def sistema(self, i=-1): return self.llamadas_ia()[i][2]["messages"][0]["content"]

    # ── Materias ─────────────────────────────────────────────────────
    def test_materias_informa_de_la_guia(self):
        j = self.c.get("/tutor/materias", params={"universidad": "UNAM", "area": "FM"}).json()
        self.assertEqual(j["guia"]["id"], "unam-area-1-2026")
        self.assertEqual(j["guia"]["materias"], ["Matemáticas", "Física"])
        j = self.c.get("/tutor/materias", params={"universidad": "UNAM", "area": "BCS"}).json()
        self.assertIsNone(j["guia"])

    # ── Temario y plan ───────────────────────────────────────────────
    def test_temario_de_la_guia_no_usa_ia(self):
        j = self.post("/tutor/temario", materia="Matemáticas").json()
        self.assertEqual(j["fuente"], "guia")
        self.assertEqual([t["titulo"] for t in j["temas"]], ["Productos notables", "Funciones"])
        self.assertEqual(j["temas"][0]["pag_ini"], 3)
        self.assertIn("Guía oficial UNAM", j["guia"]["titulo"])
        self.assertEqual(self.llamadas_ia(), [])

    def test_temario_de_materia_que_la_guia_no_trae(self):
        j = self.post("/tutor/temario", materia="Español").json()        # auto: cae a la IA libre
        self.assertEqual(j["fuente"], "libre")
        self.assertEqual(len(self.llamadas_ia()), 1)
        r = self.post("/tutor/temario", materia="Español", fuente="guia")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no tiene temas de Español", r.json()["detail"])

    def test_plan_mezcla_guia_y_libre(self):
        j = self.post("/tutor/plan").json()
        por = {m["materia"]: m for m in j["materias"]}
        self.assertEqual(por["Matemáticas"]["fuente"], "guia")
        self.assertTrue(por["Matemáticas"]["temario_generado"])
        self.assertEqual(len(por["Matemáticas"]["temas"]), 2)
        self.assertEqual(por["Español"]["fuente"], "libre")
        self.assertNotIn("Matemáticas", j["faltan_temarios"])
        self.assertIn("Español", j["faltan_temarios"])
        self.assertEqual(j["guia"]["id"], "unam-area-1-2026")
        self.assertIn("Basado en", j["aviso"])
        self.assertEqual(self.llamadas_ia(), [])                 # el plan nunca gasta IA

    def test_plan_solo_guia(self):
        j = self.post("/tutor/plan", fuente="guia").json()
        self.assertIn("Español", j["sin_guia"])
        self.assertNotIn("Español", j["faltan_temarios"])
        self.assertTrue(next(m for m in j["materias"] if m["materia"] == "Español")["sin_guia"])

    def test_plan_libre_ignora_la_guia(self):
        j = self.post("/tutor/plan", fuente="libre").json()
        self.assertIsNone(j["guia"])
        self.assertEqual(len(j["faltan_temarios"]), len(j["materias"]))

    def test_fuente_guia_sin_guia_cargada(self):
        r = self.c.post("/tutor/plan", json={"universidad": "UNAM", "area": "BCS", "fuente": "guia"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("No hay una guía oficial cargada", r.json()["detail"])
        # en auto simplemente usa la IA libre
        j = self.c.post("/tutor/plan", json={"universidad": "UNAM", "area": "BCS"}).json()
        self.assertEqual(j["fuente"], "libre")

    # ── Lección ──────────────────────────────────────────────────────
    def test_leccion_con_la_guia(self):
        j = self.post("/tutor/leccion", materia="Matemáticas", tema="Productos notables", practica=0).json()
        self.assertEqual(j["fuente"], "guia")
        self.assertEqual(j["paginas"], "3–4")
        self.assertIn("Guía oficial UNAM", j["guia"]["titulo"])
        self.assertIn("págs. 3–4 del PDF", j["aviso"])
        self.assertNotIn("sin guía oficial", j["aviso"])
        self.assertEqual(j["puntos"], ["Binomio al cuadrado", "Suma por diferencia"])     # salen de la guía
        p = self.prompt()
        self.assertIn("MATERIAL OFICIAL", p)
        self.assertIn("[Guía, pág. 3]", p)
        self.assertIn("Basa la explicación en el MATERIAL OFICIAL", p)
        self.assertIn("EXACTAMENTE estos puntos", p)
        self.assertIn("Suma por diferencia", p)
        self.assertNotIn("Cubre TODOS", p)

    def test_cache_de_la_leccion_y_huella(self):
        body = dict(materia="Matemáticas", tema="Productos notables", practica=0)
        self.assertFalse(self.post("/tutor/leccion", **body).json()["cache"])
        self.assertTrue(self.post("/tutor/leccion", **body).json()["cache"])
        self.assertEqual(len(self.llamadas_ia()), 1)
        # el plan marca la lección como generada
        plan = self.post("/tutor/plan").json()
        self.assertTrue(plan["materias"][0]["temas"][0]["leccion_generada"])
        # si la guía cambia (se vuelve a cargar con otro contenido), la lección guardada deja de valer
        g = dict(self.guias.cargar_guia("unam-area-1-2026"))
        g["fragmentos"] = g["fragmentos"][:-1]
        self.guias.guardar_guia(g)
        self.assertFalse(self.post("/tutor/plan").json()["materias"][0]["temas"][0]["leccion_generada"])
        self.assertFalse(self.post("/tutor/leccion", **body).json()["cache"])       # se regenera con la guía nueva
        self.assertTrue(self.post("/tutor/plan").json()["materias"][0]["temas"][0]["leccion_generada"])

    def test_leccion_libre_explicita(self):
        j = self.post("/tutor/leccion", materia="Matemáticas", tema="Productos notables", fuente="libre", practica=0).json()
        self.assertEqual(j["fuente"], "libre")
        self.assertIsNone(j["paginas"])
        self.assertIn("sin guía oficial", j["aviso"])
        self.assertNotIn("MATERIAL OFICIAL", self.prompt())

    def test_tema_que_la_guia_no_cubre(self):
        body = dict(materia="Matemáticas", tema="zzz qqq inexistente", practica=0)
        j = self.post("/tutor/leccion", **body).json()                    # auto → IA libre, avisando
        self.assertEqual(j["fuente"], "libre")
        self.assertIn("no cubre este tema", j["aviso"])
        r = self.post("/tutor/leccion", fuente="guia", **body)           # estricta → error claro
        self.assertEqual(r.status_code, 404)
        self.assertIn("no tiene material", r.json()["detail"])

    def test_tema_escrito_a_mano_se_busca_en_la_guia(self):
        j = self.post("/tutor/leccion", tema="velocidad media y aceleración", practica=0).json()
        self.assertEqual(j["fuente"], "guia")
        self.assertEqual(j["paginas"], "6")

    # ── Chat ─────────────────────────────────────────────────────────
    def test_chat_con_material_de_la_guia(self):
        j = self.post("/tutor/chat", materia="Física", tema="Cinemática",
                      mensajes=[{"rol": "usuario", "texto": "¿qué es la velocidad media?"}]).json()
        self.assertEqual(j["fuente"], "guia")
        self.assertEqual(j["paginas"], "6")
        self.assertIn("págs. 6", j["aviso"])
        s = self.sistema()
        self.assertIn("MATERIAL OFICIAL DE LA GUÍA", s)
        self.assertIn("[Guía, pág. 6]", s)

    def test_chat_duda_vaga_usa_el_tema_abierto(self):
        j = self.post("/tutor/chat", materia="Matemáticas", tema="Productos notables",
                      mensajes=[{"rol": "usuario", "texto": "no entendí nada"}]).json()
        self.assertEqual(j["fuente"], "guia")
        self.assertEqual(j["paginas"], "3–4")

    def test_chat_sin_relacion_con_la_guia(self):
        j = self.post("/tutor/chat", mensajes=[{"rol": "usuario", "texto": "receta de cocina"}]).json()
        self.assertEqual(j["fuente"], "libre")
        self.assertIsNone(j["paginas"])
        self.assertNotIn("MATERIAL OFICIAL", self.sistema())

    def test_chat_libre_ignora_la_guia(self):
        j = self.post("/tutor/chat", materia="Física", fuente="libre",
                      mensajes=[{"rol": "usuario", "texto": "¿qué es la velocidad media?"}]).json()
        self.assertEqual(j["fuente"], "libre")
        self.assertNotIn("MATERIAL OFICIAL", self.sistema())


if __name__ == "__main__":
    unittest.main()