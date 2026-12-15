# tests/test_guias.py — ingesta de guías oficiales y recuperación de contenido
# Ejecutar desde la raíz:  python -m unittest tests.test_guias -v
import io, os, re, shutil, tempfile, unittest

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw


def crear_pdf(ruta, paginas):
    """paginas: lista de listas de líneas. Una lista vacía = página con sólo una imagen (escaneada)."""
    c = canvas.Canvas(ruta, pagesize=A4)
    for lineas in paginas:
        if not lineas:
            img = Image.new("RGB", (600, 800), "white")
            ImageDraw.Draw(img).text((50, 50), "pagina escaneada", fill="black")
            from reportlab.lib.utils import ImageReader
            c.drawImage(ImageReader(img), 50, 100, width=450, height=600)
        else:
            y = 800
            for l in lineas:
                c.drawString(50, y, l)
                y -= 18
        c.showPage()
    c.save()


RELLENO = ("Este texto de relleno explica el tema con suficiente detalle para que la página "
           "no se considere vacía y el extractor pueda trabajar con ella. ")

PAGINAS = [
    ["Guia de estudio UNAM 2026", RELLENO, "Area de Fisico-Matematicas"],                    # 1 portada
    ["Indice", "Matemáticas", "Física", "Español", RELLENO],                                    # 2 índice (3 materias)
    ["Matemáticas", "Tema 1. Productos notables", "- Binomio al cuadrado", "- Suma por diferencia",
     RELLENO * 2],                                                                              # 3
    ["Continuamos con productos notables: el cubo de un binomio y el término común.", RELLENO * 3],  # 4
    ["Tema 2. Funciones", "- Dominio y rango", "- Funcion lineal", RELLENO * 2],                # 5
    ["Física", "Tema 1. Cinemática", "- Velocidad media", "- Aceleración", RELLENO * 2],        # 6
    ["Tema 2. Leyes de Newton", "- Inercia", "- F = m a", RELLENO * 2],                         # 7
]


class MockIA:
    """Imita al modelo: lee el prompt de temas y devuelve JSON; para visión devuelve una 'transcripción'."""
    def __init__(self):
        self.llamadas, self.fallar_en = [], None
        self.repeticion_en = set()            # nº de llamada (1, 2, …) que falla como en Ollama: "token repeat limit"
        self.repeticion_siempre_con_imagenes = False

    def __call__(self, mensajes, proveedor, modelo=None, sistema=None, temperatura=0.3, max_tokens=2500, imagenes=None):
        from backend import llm
        texto = mensajes[-1]["texto"]
        self.llamadas.append({"imagenes": imagenes, "texto": texto})
        if self.fallar_en is not None and len(self.llamadas) == self.fallar_en:
            raise llm.LLMError("servidor caído", 503)
        if len(self.llamadas) in self.repeticion_en or (imagenes and self.repeticion_siempre_con_imagenes):
            raise llm.LLMError('El proveedor de IA respondió con error 500. {"error":"prediction aborted, '
                               'token repeat limit reached"}', 502, 500)
        if imagenes:
            return {"texto": "Química\nTema 1. Mol y masa molar\n" + RELLENO * 2, "proveedor": proveedor, "modelo": modelo}
        temas, pagina = [], None
        for l in texto.split("\n"):
            m = re.match(r"\[\[Página (\d+)\]\]", l)
            if m:
                pagina = int(m.group(1))
            t = re.match(r"^Tema \d+\. (.+)$", l.strip())
            if t:
                temas.append({"titulo": t.group(1), "pagina": pagina, "puntos": []})
            elif temas and l.strip().startswith("- "):
                temas[-1]["puntos"].append(l.strip()[2:])
        import json
        return {"texto": "```json\n" + json.dumps({"temas": temas}, ensure_ascii=False) + "\n```",
                "proveedor": proveedor, "modelo": modelo}


class Base(unittest.TestCase):
    def setUp(self):
        from backend import guias, ingesta_guias, llm
        self.guias, self.ing, self.llm = guias, ingesta_guias, llm
        self.tmp = tempfile.mkdtemp()
        self.orig_dir, self.orig_completar = guias.GUIAS_DIR, llm.completar
        guias.GUIAS_DIR = os.path.join(self.tmp, "guias")
        guias._CACHE.clear()
        self.mock = MockIA()
        llm.completar = self.mock
        self.pdf = os.path.join(self.tmp, "guia.pdf")
        crear_pdf(self.pdf, PAGINAS)

    def tearDown(self):
        self.guias.GUIAS_DIR = self.orig_dir
        self.llm.completar = self.orig_completar
        self.guias._CACHE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ingerir(self, **kw):
        args = dict(ruta=self.pdf, universidad="UNAM", area="FM", anio=2026)
        args.update(kw)
        return self.ing.ingerir_guia(**args)


class TestIngesta(Base):
    def test_pdf_con_texto(self):
        r = self.ingerir()
        g = self.guias.cargar_guia(r["guia"]["id"])
        self.assertEqual(g["id"], "unam-area-1-2026")
        self.assertEqual(g["universidad"], "UNAM")
        self.assertTrue(g["area"].startswith("Area 1"))
        self.assertEqual(g["origen"]["paginas"], 7)
        mats = {m["materia"]: m for m in g["materias"]}
        self.assertEqual(set(mats), {"Matemáticas", "Física"})        # el índice (3 materias) no abre sección
        self.assertEqual([t["titulo"] for t in mats["Matemáticas"]["temas"]], ["Productos notables", "Funciones"])
        self.assertEqual(mats["Matemáticas"]["temas"][0]["puntos"], ["Binomio al cuadrado", "Suma por diferencia"])
        self.assertEqual([(t["pag_ini"], t["pag_fin"]) for t in mats["Matemáticas"]["temas"]], [(3, 4), (5, 5)])
        self.assertEqual([(t["pag_ini"], t["pag_fin"]) for t in mats["Física"]["temas"]], [(6, 6), (7, 7)])
        # la página 4 (sin título de tema) pertenece a "Productos notables"
        f4 = [f for f in g["fragmentos"] if f["pag_ini"] == 4]
        self.assertTrue(f4 and all(f["tema_id"] == "t01" and f["materia"] == "Matemáticas" for f in f4))
        # nada de portada ni índice en los fragmentos
        self.assertTrue(all(f["pag_ini"] >= 3 for f in g["fragmentos"]))
        # avisa de las materias del área que no encontró
        avisos = " ".join(r["avisos"])
        self.assertIn("Español", avisos)
        self.assertIn("rangos", avisos)
        self.assertEqual(len(g["huella"]), 40)

    def test_rangos_manuales(self):
        r = self.ingerir(rangos="Matemáticas=3-5, Física=6-7, Español=1-1")
        g = self.guias.cargar_guia(r["guia"]["id"])
        self.assertIn("Español", {m["materia"] for m in g["materias"]})   # forzada por rango manual
        self.assertEqual({m["materia"] for m in r["guia"]["materias"]}, {"Matemáticas", "Física", "Español"})

    def test_rangos_invalidos(self):
        for malo in ("Cocina=1-2", "Matemáticas=5-2", "Matemáticas 3 a"):
            with self.assertRaises(self.ing.IngestaError):
                self.ingerir(rangos=malo)

    def test_reanudable(self):
        self.mock.fallar_en = 2                                # la 2ª llamada a la IA falla
        with self.assertRaises(self.ing.IngestaError) as cm:
            self.ingerir()
        self.assertIn("servidor caído", str(cm.exception))
        self.assertIn("Física, páginas 6–7", str(cm.exception))        # dice en qué parte falló
        hechas = len(self.mock.llamadas)
        self.assertEqual(hechas, 2)
        self.assertTrue(os.path.exists(self.ing._ruta_progreso("unam-area-1-2026")))
        self.mock.fallar_en = None
        self.mock.llamadas.clear()
        self.ingerir()
        self.assertEqual(len(self.mock.llamadas), 1)           # sólo repite lo que faltaba (la 1ª ya estaba)
        self.assertFalse(os.path.exists(self.ing._ruta_progreso("unam-area-1-2026")))

    def test_cancelar(self):
        n = {"i": 0}
        def cancelar():
            n["i"] += 1
            return n["i"] > 1
        with self.assertRaises(self.ing.IngestaCancelada):
            self.ingerir(cancelar=cancelar)

    def test_ia_devuelve_basura_no_rompe(self):
        self.mock_original = self.llm.completar
        self.llm.completar = lambda *a, **k: {"texto": "no soy json", "proveedor": "local", "modelo": "x"}
        r = self.ingerir()
        self.assertTrue(any("no devolvió temas válidos" in a for a in r["avisos"]))
        g = self.guias.cargar_guia(r["guia"]["id"])
        # cada materia detectada queda con un solo tema "genérico" para que el tutor tenga algo
        self.assertEqual([t["titulo"] for t in g["materias"][0]["temas"]], ["Matemáticas"])

    def test_ventana_atorada_no_aborta_y_se_reintenta_al_reanudar(self):
        self.mock.repeticion_en = {1}                          # la 1ª llamada de temas se atora
        r = self.ingerir()
        self.assertTrue(any("se atoró repitiendo" in a for a in r["avisos"]))
        g = self.guias.cargar_guia(r["guia"]["id"])
        self.assertEqual({m["materia"] for m in g["materias"]}, {"Matemáticas", "Física"})   # la guía se arma igual
        self.assertEqual(g["materias"][0]["temas"][0]["titulo"], "Matemáticas")              # sin temas: tema genérico

    def test_pagina_atorada_se_omite_con_aviso(self):
        ruta = os.path.join(self.tmp, "mixta.pdf")
        crear_pdf(ruta, PAGINAS + [[], [], [], []])            # +4 páginas escaneadas (8 a 11)
        self.mock.repeticion_en = {1}                          # la primera transcripción se atora (1 de 4 = 25%)
        r = self.ingerir(ruta=ruta, rangos="Química=9-11")
        self.assertTrue(any("Página 8" in a and "se omitió" in a for a in r["avisos"]))
        g = self.guias.cargar_guia(r["guia"]["id"])
        self.assertIn("Química", {m["materia"] for m in g["materias"]})                      # las demás sí entraron

    def test_muchas_paginas_atoradas_abortan_con_consejo(self):
        ruta = os.path.join(self.tmp, "escaneada3.pdf")
        crear_pdf(ruta, [[], [], []])
        self.mock.repeticion_siempre_con_imagenes = True
        with self.assertRaises(self.ing.IngestaError) as cm:
            self.ingerir(ruta=ruta)
        self.assertIn("3 de 3 páginas", str(cm.exception))
        self.assertIn("otro modelo", str(cm.exception))

    def test_error_de_servidor_en_vision_aborta_con_la_pagina(self):
        ruta = os.path.join(self.tmp, "escaneada1.pdf")
        crear_pdf(ruta, PAGINAS + [[]])
        self.mock.fallar_en = 1
        with self.assertRaises(self.ing.IngestaError) as cm:
            self.ingerir(ruta=ruta)
        self.assertIn("Página 8", str(cm.exception))
        self.assertIn("servidor caído", str(cm.exception))

    def test_colapsar_repeticiones(self):
        c = self.ing.colapsar_repeticiones
        self.assertEqual(c("Álgebra ..................... 12"), "Álgebra ... 12")
        self.assertEqual(c("Título\n-----------------\ntexto"), "Título\n---\ntexto")
        self.assertEqual(c("a\nlínea\nlínea\nlínea\nlínea\nlínea\nb"), "a\nlínea\nb")
        self.assertEqual(c("Todo normal. Con puntos, y comas..."), "Todo normal. Con puntos, y comas...")
        self.assertEqual(c("1. 2. 3. 4. 5. 6. 7."), "1. 2. 3. 4. 5. 6. 7.")

    def test_tamano_de_imagen_configurable(self):
        from PIL import Image
        img = Image.new("RGB", (3000, 2000), "white")
        grande = Image.open(io.BytesIO(self.ing._a_jpeg(img)))
        self.assertEqual(max(grande.size), 1800)
        os.environ["GUIA_IMAGEN_LADO"] = "1000"
        try:
            chica = Image.open(io.BytesIO(self.ing._a_jpeg(img)))
            self.assertEqual(max(chica.size), 1000)
            os.environ["GUIA_IMAGEN_LADO"] = "basura"
            self.assertEqual(self.ing._lado_max(), 1800)
        finally:
            os.environ.pop("GUIA_IMAGEN_LADO", None)

    def test_el_prompt_de_transcripcion_pide_omitir_puntos(self):
        self.assertIn("Omite las líneas de puntos", self.ing.PROMPT_TRANSCRIBIR)

    def test_txt(self):
        ruta = os.path.join(self.tmp, "guia.txt")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("\f".join("\n".join(p) for p in PAGINAS))
        r = self.ingerir(ruta=ruta)
        self.assertEqual({m["materia"] for m in r["guia"]["materias"]}, {"Matemáticas", "Física"})

    def test_pdf_escaneado_usa_vision(self):
        ruta = os.path.join(self.tmp, "escaneada.pdf")
        crear_pdf(ruta, PAGINAS + [[]])                        # +1 página que es sólo una imagen
        r = self.ingerir(ruta=ruta, rangos="Química=8-8")
        con_img = [c for c in self.mock.llamadas if c["imagenes"]]
        self.assertEqual(len(con_img), 1)
        self.assertEqual(con_img[0]["imagenes"][0]["mime"], "image/jpeg")
        self.assertIn("Transcribe", con_img[0]["texto"])
        g = self.guias.cargar_guia(r["guia"]["id"])
        quim = [m for m in g["materias"] if m["materia"] == "Química"]
        self.assertTrue(quim and quim[0]["temas"][0]["titulo"] == "Mol y masa molar")

    def test_vision_nunca_con_pdf_escaneado(self):
        ruta = os.path.join(self.tmp, "solo_img.pdf")
        crear_pdf(ruta, [[], [], []])
        with self.assertRaises(self.ing.IngestaError):
            self.ingerir(ruta=ruta, vision="nunca")
        r = self.ingerir(ruta=ruta, vision="auto")                    # con visión sí se puede leer
        self.assertEqual(len([c for c in self.mock.llamadas if c["imagenes"]]), 3)
        self.assertEqual(r["guia"]["materias"][0]["materia"], "Química")

    def test_carpeta_de_imagenes(self):
        carpeta = os.path.join(self.tmp, "imgs"); os.makedirs(carpeta)
        for i in range(2):
            Image.new("RGB", (200, 200), "white").save(os.path.join(carpeta, f"p{i}.jpg"))
        r = self.ingerir(ruta=carpeta, rangos="Química=1-2")
        self.assertEqual(len([c for c in self.mock.llamadas if c["imagenes"]]), 2)
        self.assertEqual(r["guia"]["materias"][0]["materia"], "Química")

    def test_errores_de_entrada(self):
        with self.assertRaises(self.ing.IngestaError):
            self.ingerir(ruta=os.path.join(self.tmp, "no_existe.pdf"))
        with self.assertRaises(self.ing.IngestaError):
            self.ingerir(universidad="Universidad Inventada")      # sin reglas ni materias
        r = self.ingerir(universidad="Universidad Inventada", area="X", materias=["Matemáticas", "Física"])
        self.assertEqual(r["guia"]["universidad"], "Universidad Inventada")
        ruta = os.path.join(self.tmp, "x.docx"); open(ruta, "w").write("x")
        with self.assertRaises(self.ing.IngestaError):
            self.ingerir(ruta=ruta)


class TestRecuperacion(Base):
    def setUp(self):
        super().setUp()
        self.ingerir()
        self.g = self.guias.guia_para("UNAM", "Area 1: Ciencias Físico-Matemáticas y de las Ingenierías")

    def test_guia_para(self):
        self.assertIsNotNone(self.g)
        self.assertIsNone(self.guias.guia_para("UNAM", "Area 2: Ciencias Biológicas, Químicas y de la Salud"))
        self.assertIsNone(self.guias.guia_para("IPN", "x"))
        self.assertIsNone(self.guias.guia_para(None, None))

    def test_temario(self):
        self.assertEqual([t["titulo"] for t in self.guias.temario_materia(self.g, "matematicas")],
                         ["Productos notables", "Funciones"])
        self.assertEqual(self.guias.temario_materia(self.g, "Cocina"), [])

    def test_contexto_de_un_tema_del_temario(self):
        c = self.guias.contexto_leccion(self.g, "Matemáticas", "Productos notables")
        self.assertEqual(c["paginas"], "3–4")
        self.assertTrue(all(f["pag_ini"] in (3, 4) for f in c["fragmentos"]))
        self.assertEqual(c["guia_id"], "unam-area-1-2026")
        txt = self.guias.formatear_para_prompt(c)
        self.assertIn("[Guía, pág. 3", txt)
        self.assertIn("Productos notables", txt)

    def test_contexto_de_tema_libre_por_palabras(self):
        c = self.guias.contexto_leccion(self.g, None, "inercia y leyes de Newton")
        self.assertIsNotNone(c)
        self.assertEqual(c["paginas"], "7")
        self.assertIsNone(self.guias.contexto_leccion(self.g, "Física", "zzz qqq inexistente"))
        self.assertIsNone(self.guias.contexto_leccion(self.g, "Matemáticas", "inercia de Newton"))  # esa materia no lo trae

    def test_contexto_de_chat(self):
        c = self.guias.contexto_consulta(self.g, "Física", "¿qué es la velocidad media?")
        self.assertEqual(c["paginas"], "6")
        self.assertIsNone(self.guias.contexto_consulta(self.g, "Física", "receta de cocina"))

    def test_presupuesto_de_caracteres(self):
        c = self.guias.contexto_leccion(self.g, "Matemáticas", "Productos notables", max_chars=450)
        self.assertEqual(len(c["fragmentos"]), 1)
        c = self.guias.contexto_leccion(self.g, "Matemáticas", "Productos notables", max_chars=5000)
        self.assertEqual(len(c["fragmentos"]), 2)

    def test_huella_cambia_si_cambia_el_contenido(self):
        h1 = self.g["huella"]
        otro = dict(self.g); otro["fragmentos"] = self.g["fragmentos"][:-1]
        self.guias.guardar_guia(otro)
        self.assertNotEqual(self.guias.cargar_guia(otro["id"])["huella"], h1)

    def test_id_invalido_y_eliminar(self):
        self.assertIsNone(self.guias.cargar_guia("../../etc/passwd"))
        self.assertFalse(self.guias.eliminar_guia("../x"))
        self.assertTrue(self.guias.eliminar_guia("unam-area-1-2026"))
        self.assertEqual(self.guias.listar_guias(), [])

    def test_bm25(self):
        p = self.guias._bm25("velocidad media", ["la velocidad media se calcula", "otra cosa", "velocidad"])
        self.assertGreater(p[0], p[2]); self.assertEqual(p[1], 0.0)


if __name__ == "__main__":
    unittest.main()