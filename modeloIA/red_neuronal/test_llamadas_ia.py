"""Pruebas del manejo de errores de las APIs de IA (sin red).

    python -m unittest tests.test_llamadas_ia -v      (desde la raíz del proyecto)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
                                "modeloIA", "red_neuronal"))
import llamadas_ia as L  # noqa: E402


class TestReintentos(unittest.TestCase):
    def test_reintenta_429_y_luego_funciona(self):
        esperas, llamadas = [], {"n": 0}

        def f():
            llamadas["n"] += 1
            if llamadas["n"] < 3:
                raise L.ErrorHTTP(429, "límite de uso")
            return "ok"
        self.assertEqual(L.con_reintentos(f, dormir=esperas.append), "ok")
        self.assertEqual(esperas, [5, 15])

    def test_se_rinde_tras_agotar_los_reintentos(self):
        esperas, llamadas = [], {"n": 0}

        def f():
            llamadas["n"] += 1
            raise L.ErrorHTTP(503, "ocupado")
        with self.assertRaises(L.ErrorHTTP) as cm:
            L.con_reintentos(f, dormir=esperas.append)
        self.assertEqual(cm.exception.codigo, 503)
        self.assertEqual(llamadas["n"], 4)
        self.assertEqual(esperas, [5, 15, 45])

    def test_no_reintenta_fatales_ni_errores_de_la_peticion(self):
        for error in (L.ErrorHTTP(403, "clave filtrada"), L.ErrorHTTP(404, "modelo"),
                      L.ErrorHTTP(400, "payload malo"), ValueError("x")):
            llamadas = {"n": 0}

            def f():
                llamadas["n"] += 1
                raise error
            with self.assertRaises(type(error)):
                L.con_reintentos(f, dormir=lambda s: self.fail("no debía esperar"))
            self.assertEqual(llamadas["n"], 1, error)

    def test_es_fatal(self):
        self.assertTrue(all(L.es_fatal(L.ErrorHTTP(c, "")) for c in (401, 403, 404)))
        self.assertFalse(any(L.es_fatal(L.ErrorHTTP(c, "")) for c in (400, 429, 500)))
        self.assertFalse(L.es_fatal(Exception("Error HTTP 403")))


class TestMensajes(unittest.TestCase):
    def test_clave_rechazada(self):
        m = L.explicar_error(L.ErrorHTTP(403, "Your API key was reported as leaked"), "Google Gemini",
                             key_url="https://aistudio.google.com/app/apikey")
        self.assertIn("403", m)
        self.assertIn("reported as leaked", m)
        self.assertIn("aistudio.google.com", m)
        self.assertIn("GitHub", m)

    def test_modelo_retirado(self):
        m = L.explicar_error(L.ErrorHTTP(404, "no longer available"), "Google Gemini",
                             modelo="gemini-2.0-flash", modelo_env="GEMINI_MODEL")
        self.assertIn("gemini-2.0-flash", m)
        self.assertIn("GEMINI_MODEL", m)
        self.assertIn("Revisa el nombre", L.explicar_error(L.ErrorHTTP(404, "x"), "Ollama", modelo="llava"))


class TestFallos(unittest.TestCase):
    def test_se_detiene_tras_tres_seguidos_y_el_exito_reinicia_la_cuenta(self):
        f = L.Fallos()
        self.assertFalse(f.registrar("a", "e"))
        self.assertFalse(f.registrar("b", "e"))
        f.exito()
        self.assertFalse(f.registrar("c", "e"))
        self.assertFalse(f.registrar("d", "e"))
        self.assertTrue(f.registrar("e", "e"))
        self.assertTrue(f.detenido)
        self.assertIn("Se detuvo tras 3 fallos seguidos", f.lista[-1])


class TestResumenYTamano(unittest.TestCase):
    MSG = ("Error HTTP 413: Request too large for model `qwen/qwen3.8-27b` on input tokens per min (TPM): "
           "Limit 6000, Requested 9500, please reduce your message size")

    def test_errores_iguales_se_agrupan_y_el_mensaje_va_completo(self):
        f = L.Fallos()
        for i in (1, 2, 3):
            f.registrar(f"Páginas {i}", self.MSG)
        r = f.resumen()
        self.assertEqual(len(r), 2)                                   # el error agrupado + el aviso de que se detuvo
        self.assertIn("3 partes con el mismo error (Páginas 1 … Páginas 3)", r[0])
        self.assertIn("Limit 6000, Requested 9500", r[0])             # antes se cortaba a 160 caracteres
        self.assertEqual(r[0].count("Limit 6000"), 1)
        self.assertIn("Se detuvo tras 3 fallos seguidos", r[1])

    def test_errores_distintos_van_por_separado(self):
        f = L.Fallos()
        f.registrar("Parte 1", "timeout")
        f.registrar("Parte 2", "JSON dañado")
        self.assertEqual(f.resumen(), ["Parte 1: timeout", "Parte 2: JSON dañado"])

    def test_explicar_tamano(self):
        m = L.explicar_tamano(L.ErrorHTTP(413, "Limit 6000, Requested 9500"), "Groq")
        for esperado in ("Groq", "413", "Limit 6000, Requested 9500", "Gemini", "IA_ESCALA_PAGINA"):
            self.assertIn(esperado, m)


if __name__ == "__main__":
    unittest.main()