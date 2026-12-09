"""Pruebas de la extracción en dos pasadas y del esquema v2 (sin red, sin Tkinter).

    python -m unittest tests.test_extraccion_imagenes -v      (desde la raíz del proyecto)
Los casos con PDF de texto necesitan `pip install reportlab` (si falta se omiten).
"""
import json
import os
import re
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(RAIZ, "modeloIA", "red_neuronal"))

import esquema_dataset as E          # noqa: E402
import extraccion_imagenes as X      # noqa: E402

try:
    from reportlab.pdfgen import canvas
    HAY_REPORTLAB = True
except ImportError:
    HAY_REPORTLAB = False

MAGENTA, CYAN = (255, 0, 255), (0, 255, 255)


def cerca(a, b, tol=60):
    return all(abs(u - v) <= tol for u, v in zip(a, b))     # el PDF recomprime en JPEG


def caja_de_color(img, color):
    """Caja (0-1000) del color dado en la imagen: hace de 'modelo de visión' perfecto."""
    px = img.convert("RGB").load()
    w, h = img.size
    xs, ys = [], []
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            if cerca(px[x, y], color):
                xs.append(x); ys.append(y)
    if not xs:
        return None
    return {"x_min": min(xs) * 1000 // w, "y_min": min(ys) * 1000 // h,
            "x_max": max(xs) * 1000 // w, "y_max": max(ys) * 1000 // h}


def pagina_sintetica(figuras):
    """Página 612x792 con texto y rectángulos de color; devuelve la imagen PIL."""
    img = Image.new("RGB", (612, 792), "white")
    d = ImageDraw.Draw(img)
    d.text((50, 40), "Examen de prueba", fill="black")
    for caja, color in figuras:
        d.rectangle(caja, fill=color)
    return img


def vision_falsa(paginas_png, colores_por_numero, ignorar=(), basura=False, extra_por_pagina=None):
    """Modelo falso que localiza figuras por color (hace de modelo de visión perfecto)."""
    llamadas = []

    def llamar(imagenes_b64, prompt):
        llamadas.append(prompt)
        if basura:
            return "no puedo ayudarte con eso"
        import base64, io
        pil = Image.open(io.BytesIO(base64.b64decode(imagenes_b64[0])))
        figuras = []
        for ident, numero in re.findall(r'"id": "([^"]+)",\s*"numero": (\d+|null)', prompt):
            if numero in ignorar:
                figuras.append({"id": ident, "encontrada": False})
                continue
            bbox = caja_de_color(pil, colores_por_numero[numero])
            figuras.append({"id": ident, "encontrada": bbox is not None, "bbox": bbox})
        out = {"figuras": figuras}
        pagina = int(re.search(r'"id": "p(\d+)-', prompt).group(1))
        if extra_por_pagina and pagina in extra_por_pagina:
            out["otras"] = extra_por_pagina[pagina]
        return "```json\n" + json.dumps(out) + "\n```"
    llamar.llamadas = llamadas
    return llamar


class TestPasada1(unittest.TestCase):
    def test_trocear_no_parte_marcadores_y_conserva_pagina(self):
        texto = "".join(X.con_marcador(n, f"texto de la pagina {n} " * 30) for n in range(1, 6))
        for tam in (97, 200, 333):
            chunks = X.trocear_con_paginas(texto, tam)
            self.assertGreater(len(chunks), 3)
            for c in chunks:
                self.assertTrue(c.startswith("[[PÁGINA"), c[:30])
                self.assertEqual(c.count("[["), c.count("]]"), "marcador partido")
                self.assertNotIn("PÁGINA ]]", c)
            sin = lambda t: re.sub(r"\[\[PÁGINA \d+\]\](?: \(continuación\))?\n?", "", t)
            self.assertEqual(re.sub(r"\s+", "", sin("".join(chunks))), re.sub(r"\s+", "", sin(texto)))

    def test_trocear_sin_marcadores_equivale_al_corte_simple(self):
        texto = "palabra " * 500
        esperado = [texto[i:i + 700].strip() for i in range(0, len(texto), 700) if texto[i:i + 700].strip()]
        self.assertEqual(X.trocear_con_paginas(texto, 700), esperado)

    def test_marcar_fuente(self):
        ps = [{"pregunta": "¿Qué muestra la figura 1?", "numero": "14", "pagina": 2, "tiene_imagen": "sí",
               "ubicacion_imagen": "OPCIONES"},
              {"pregunta": "Mira el siguiente mapa", "numero": None, "pagina": "x", "tiene_imagen": False,
               "ubicacion_imagen": "raro"},
              {"pregunta": "2+2", "tiene_imagen": False}]
        X.marcar_fuente(ps, "ex.pdf", offset_pagina=3)
        self.assertEqual(ps[0]["fuente"], {"archivo": "ex.pdf", "pagina": 5, "numero": 14})
        self.assertEqual(ps[0]["_imagen"], {"esperada": True, "rol": "opciones", "sospechosa": False})
        self.assertEqual(ps[1]["fuente"]["pagina"], None)
        self.assertEqual(ps[1]["_imagen"], {"esperada": False, "rol": None, "sospechosa": True})
        self.assertFalse(ps[2]["_imagen"]["sospechosa"])
        for p in ps:
            for k in ("pagina", "numero", "tiene_imagen", "ubicacion_imagen"):
                self.assertNotIn(k, p)

    def test_normalizar_bbox(self):
        ok = X.normalizar_bbox({"x_min": 100, "y_min": 200, "x_max": 500, "y_max": 600})
        self.assertEqual(ok, (0.1, 0.2, 0.5, 0.6))
        self.assertEqual(X.normalizar_bbox({"x_min": 500, "y_min": 600, "x_max": 100, "y_max": 200}), ok)
        self.assertEqual(X.normalizar_bbox({"x_min": .1, "y_min": .2, "x_max": .5, "y_max": .6}), ok)
        self.assertEqual(X.normalizar_bbox({"box_2d": [200, 100, 600, 500]}), ok)   # y,x,y,x (Gemini)
        for malo in ({"x_min": 0, "y_min": 0, "x_max": 1900, "y_max": 1200},      # píxeles
                     {"x_min": 0, "y_min": 0, "x_max": 1000, "y_max": 1000},      # toda la página
                     {"x_min": 10, "y_min": 10, "x_max": 12, "y_max": 12},        # diminuta
                     {"x_min": 1}, None, [1, 2, 3, 4], {"x_min": "a", "y_min": 1, "x_max": 2, "y_max": 3}):
            self.assertIsNone(X.normalizar_bbox(malo), malo)


class TestLecturaPDF(unittest.TestCase):
    @unittest.skipUnless(HAY_REPORTLAB, "falta reportlab")
    def test_pdf_mixto_se_clasifica_pagina_por_pagina(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = os.path.join(tmp, "escaneo.png")
            pagina_sintetica([((100, 300, 300, 420), MAGENTA)]).save(png)
            ruta = os.path.join(tmp, "mixto.pdf")
            c = canvas.Canvas(ruta, pagesize=(612, 792))
            c.drawString(60, 740, "1. Esta es una pagina con bastante texto para ser considerada pagina de texto normal.")
            c.showPage()                                                     # 1: texto
            c.drawImage(png, 0, 0, width=612, height=792)
            c.showPage()                                                     # 2: escaneada (solo imagen)
            c.showPage()                                                     # 3: en blanco
            c.drawString(60, 740, "Fig. 1")
            c.rect(100, 300, 200, 120, fill=1)
            c.showPage()                                                     # 4: figura vectorial, casi sin texto
            c.drawString(60, 740, "Fin del examen. Gracias.")
            c.showPage()                                                     # 5: texto corto, sin imágenes
            c.drawString(60, 740, "6. Otra pagina con suficiente texto para que cuente como texto y no como imagen escaneada.")
            c.showPage()                                                     # 6: texto
            c.save()
            texto, paginas_img, total = X.leer_pdf_por_paginas(ruta)
        self.assertEqual(total, 6)
        self.assertEqual(re.findall(r"\[\[PÁGINA (\d+)\]\]", texto), ["1", "5", "6"])
        self.assertEqual(paginas_img, [2, 4])                                # la página 3 (vacía) se omite

    def test_marcar_fuente_con_paginas_no_contiguas(self):
        ps = [{"pregunta": "a", "pagina": 1}, {"pregunta": "b", "pagina": 2}, {"pregunta": "c", "pagina": 3}]
        X.marcar_fuente(ps, "m.pdf", paginas=[2, 4])
        self.assertEqual([p["fuente"]["pagina"] for p in ps], [2, 4, None])


class TestPasada2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.assets = os.path.join(self.tmp.name, "assets")
        self.addCleanup(self.tmp.cleanup)

    def preguntas(self):
        ps = [
            {"pregunta": "¿Cuál es la capital?", "fuente": {"archivo": "e.pdf", "pagina": 1, "numero": 1},
             "_imagen": {"esperada": False, "rol": None, "sospechosa": False}},
            {"pregunta": "Según la figura, ¿cuánto vale x?", "fuente": {"archivo": "e.pdf", "pagina": 1, "numero": 2},
             "_imagen": {"esperada": True, "rol": "enunciado", "sospechosa": False}},
            {"pregunta": "Con la siguiente gráfica, responde", "fuente": {"archivo": "e.pdf", "pagina": 2, "numero": 3},
             "_imagen": {"esperada": True, "rol": "compartida", "sospechosa": False}},
            {"pregunta": "Con la misma gráfica, calcula", "fuente": {"archivo": "e.pdf", "pagina": 2, "numero": 4},
             "_imagen": {"esperada": True, "rol": "compartida", "sospechosa": False}},
            {"pregunta": "Observa el esquema del texto", "fuente": {"archivo": "e.pdf", "pagina": 2, "numero": 5},
             "_imagen": {"esperada": False, "rol": None, "sospechosa": True}},
        ]
        return ps

    def pdf_de_imagenes(self):
        p1 = pagina_sintetica([((100, 300, 300, 420), MAGENTA)])
        p2 = pagina_sintetica([((150, 200, 450, 380), CYAN)])
        ruta = os.path.join(self.tmp.name, "escaneado.pdf")
        p1.save(ruta, save_all=True, append_images=[p2], resolution=72)
        return ruta

    def test_flujo_completo_pdf_escaneado(self):
        ruta = self.pdf_de_imagenes()
        vision = vision_falsa(None, {"2": MAGENTA, "3": CYAN, "4": CYAN, "5": CYAN}, ignorar=("5",))
        ps = self.preguntas()
        avisos = X.localizar_imagenes(ps, ruta, vision, self.assets, pausa=0)
        self.assertEqual(avisos, [])                       # la "posible" no encontrada no avisa
        self.assertEqual(len(vision.llamadas), 2)          # solo 2 páginas con imágenes, 1 llamada por página
        self.assertNotIn("imagenes", ps[0])
        self.assertNotIn("imagenes", ps[4])
        r2, r3, r4 = (ps[i]["imagenes"][0] for i in (1, 2, 3))
        self.assertEqual(r2["rol"], "enunciado")
        self.assertEqual(r3["rol"], "compartida")
        self.assertEqual(r3["ruta"], r4["ruta"], "la figura compartida debe ser un solo archivo")
        self.assertEqual(ps[1]["imagen_path"], r2["ruta"])
        self.assertEqual(len(os.listdir(self.assets)), 2)
        for r, color in ((r2, MAGENTA), (r3, CYAN)):
            im = Image.open(r["ruta"]).convert("RGB")
            datos = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
            n = sum(1 for px in datos if cerca(px, color))
            self.assertGreater(n / (im.size[0] * im.size[1]), 0.80, "el recorte debe ser casi todo la figura")
            self.assertLess(im.size[0] * im.size[1], 1224 * 1584 * 0.15, "no debe ser la página completa")  # página a escala 2

    def test_avisos_de_conciliacion(self):
        ruta = self.pdf_de_imagenes()
        ps = self.preguntas()
        # q2 marcada con imagen pero el modelo dice que no está; extra: figura huérfana en pág. 2 (esquina)
        extra = [{"bbox": {"x_min": 700, "y_min": 700, "x_max": 900, "y_max": 900}, "comentario": "logo"}]
        vision = vision_falsa(None, {"2": MAGENTA, "3": CYAN, "4": CYAN, "5": CYAN}, ignorar=("2",),
                              extra_por_pagina={2: extra})
        avisos = X.localizar_imagenes(ps, ruta, vision, self.assets, pausa=0)
        self.assertEqual(len(avisos), 2, avisos)
        self.assertIn("Pregunta 2 (pág. 1)", avisos[0])
        self.assertIn("figura sin pregunta", avisos[1])
        self.assertNotIn("imagenes", ps[1])

    def test_pagina_con_respuesta_basura_no_detiene_las_demas(self):
        ruta = self.pdf_de_imagenes()
        ps = self.preguntas()
        buenas = vision_falsa(None, {"2": MAGENTA, "3": CYAN, "4": CYAN, "5": CYAN})
        n = {"i": 0}

        def mixta(imgs, prompt):
            n["i"] += 1
            return "no puedo ayudar" if n["i"] == 1 else buenas(imgs, prompt)
        avisos = X.localizar_imagenes(ps, ruta, mixta, self.assets, pausa=0)
        self.assertEqual(len(avisos), 1, avisos)
        self.assertIn("Página 1", avisos[0])
        self.assertIn("Pregunta 2 (pág. 1)", avisos[0])     # dice qué pregunta se quedó sin imagen
        self.assertIn("imagenes", ps[2])                   # la pág. 2 sí se procesó

    def test_sin_pagina_pagina_fuera_de_rango_y_formatos_sin_paginas(self):
        ruta = self.pdf_de_imagenes()
        ps = self.preguntas()
        ps[1]["fuente"]["pagina"] = None
        ps[2]["fuente"]["pagina"] = 9
        vision = vision_falsa(None, {"4": CYAN, "5": CYAN})
        avisos = X.localizar_imagenes(ps, ruta, vision, self.assets, pausa=0)
        self.assertEqual(sum("en qué página" in a for a in avisos), 2, avisos)
        self.assertIn("imagenes", ps[3])
        avisos = X.localizar_imagenes(self.preguntas(), "examen.docx", vision, self.assets)
        self.assertEqual(len(avisos), 1)
        self.assertIn("adjúntalas a mano", avisos[0])

    def test_error_fatal_de_la_api_aborta_en_vez_de_avisar_pagina_por_pagina(self):
        from llamadas_ia import ErrorHTTP
        ruta = self.pdf_de_imagenes()
        llamadas = []

        def vision(imgs, prompt):
            llamadas.append(1)
            raise ErrorHTTP(404, "modelo retirado")
        with self.assertRaises(ErrorHTTP):
            X.localizar_imagenes(self.preguntas(), ruta, vision, self.assets, pausa=0)
        self.assertEqual(len(llamadas), 1)

    def test_imagen_suelta_usa_pagina_1_aunque_la_ia_no_la_diga(self):
        ruta = os.path.join(self.tmp.name, "foto.png")
        pagina_sintetica([((100, 300, 300, 420), MAGENTA)]).save(ruta)
        ps = [{"pregunta": "Según la figura", "fuente": {"archivo": "foto.png", "pagina": None, "numero": 1},
               "_imagen": {"esperada": True, "rol": "enunciado", "sospechosa": False}}]
        avisos = X.localizar_imagenes(ps, ruta, vision_falsa(None, {"1": MAGENTA}), self.assets, pausa=0)
        self.assertEqual(avisos, [])
        self.assertEqual(len(ps[0]["imagenes"]), 1)

    @unittest.skipUnless(HAY_REPORTLAB, "falta reportlab")
    def test_pdf_con_texto_y_marcadores_de_pagina(self):
        import pdfplumber
        ruta = os.path.join(self.tmp.name, "digital.pdf")
        c = canvas.Canvas(ruta, pagesize=(612, 792))
        for n in (1, 2, 3):
            c.drawString(60, 740, f"{n}. Pregunta de la pagina {n}")
            c.showPage()
        c.save()
        texto = ""
        with pdfplumber.open(ruta) as pdf:
            for i, pg in enumerate(pdf.pages):
                texto += X.con_marcador(i + 1, pg.extract_text())
        self.assertEqual(re.findall(r"\[\[PÁGINA (\d+)\]\]", texto), ["1", "2", "3"])
        self.assertEqual(X.contar_paginas(ruta), 3)


class TestEsquema(unittest.TestCase):
    def test_migrar_es_aditivo_e_idempotente(self):
        v1 = {"id": "a", "pregunta": "¿?", "opciones": ["A) x", "B) y", "C) z", "D) w"], "respuesta": "B",
              "imagen_path": "modeloIA/dataset/assets/img_1.jpg", "grupo_visual": "mapa", "imagen": None}
        v2 = E.migrar_pregunta(v1)
        for k, v in v1.items():
            self.assertEqual(v2[k], v)
        self.assertEqual(v2["esquema"], 2)
        self.assertEqual(v2["imagenes"], [{"ruta": "modeloIA/dataset/assets/img_1.jpg", "rol": "enunciado"}])
        self.assertIsNone(v2["fuente"])
        self.assertEqual(E.migrar_pregunta(v2), v2)
        sin = E.migrar_pregunta({"pregunta": "q", "opciones": [], "respuesta": "A"})
        self.assertEqual(sin["imagenes"], [])
        self.assertNotIn("imagen_path", sin)

    def test_migrar_corrige_rutas_de_imagen_antiguas(self):
        with tempfile.TemporaryDirectory() as raiz:
            os.makedirs(os.path.join(raiz, "modeloIA", "dataset", "assets"))
            open(os.path.join(raiz, "modeloIA", "dataset", "assets", "a.jpg"), "wb").close()
            viejo = {"pregunta": "q", "opciones": ["a", "b", "c", "d"], "respuesta": "A", "imagen_path": "dataset/assets/a.jpg"}
            nuevo = E.migrar_pregunta(viejo, raiz=raiz)
            self.assertEqual(nuevo["imagen_path"], "modeloIA/dataset/assets/a.jpg")
            self.assertEqual(nuevo["imagenes"][0]["ruta"], "modeloIA/dataset/assets/a.jpg")
            self.assertEqual(E.migrar_pregunta(nuevo, raiz=raiz), nuevo)               # idempotente
            self.assertEqual(E.validar_pregunta(nuevo, raiz=raiz), [])
            inexistente = E.migrar_pregunta({"pregunta": "q", "imagen_path": "dataset/assets/z.jpg"}, raiz=raiz)
            self.assertEqual(inexistente["imagen_path"], "dataset/assets/z.jpg")        # no inventa rutas

    def test_preparar_para_guardar(self):
        q = E.preparar_para_guardar({"pregunta": "q", "_imagen": {"x": 1}, "imagenes": [{"ruta": "a.png", "rol": "enunciado"}]})
        self.assertNotIn("_imagen", q)
        self.assertEqual(q["imagen_path"], "a.png")
        self.assertRegex(q["creado"], r"^\d{4}-\d{2}-\d{2}$")

    def test_validar(self):
        ok = {"pregunta": "q", "opciones": "A) 1 ; B) 2 ; C) 3 ; D) 4", "respuesta": "d"}
        self.assertEqual(E.validar_pregunta(ok), [])
        self.assertIn("tiene 3 opciones (se esperan 4)",
                      E.validar_pregunta({"pregunta": "q", "opciones": ["a", "b", "c"], "respuesta": "A"}))
        self.assertTrue(any("relleno" in m for m in
                            E.validar_pregunta({"pregunta": "q", "opciones": ["A,B,C,D"], "respuesta": "A"})))
        self.assertTrue(any("fuera de rango" in m for m in
                            E.validar_pregunta({"pregunta": "q", "opciones": ["a", "b", "c"], "respuesta": "D"})))
        self.assertTrue(any("imagen no encontrada" in m for m in
                            E.validar_pregunta({**ok, "imagenes": [{"ruta": "no/existe.png", "rol": "enunciado"}]})))
        self.assertTrue(any("rol" in m for m in
                            E.validar_pregunta({**ok, "imagenes": [{"ruta": __file__, "rol": "x"}]}, raiz="/")))


if __name__ == "__main__":
    unittest.main()