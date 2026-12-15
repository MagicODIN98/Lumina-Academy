"""Pruebas del progreso guardado y del rescate de JSON dañado (sin red).

    python -m unittest tests.test_progreso_ia -v      (desde la raíz del proyecto)
"""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
                                "modeloIA", "red_neuronal"))
import extraccion_imagenes as X  # noqa: E402
import llamadas_ia as L          # noqa: E402
import progreso_ia as P          # noqa: E402


class TestProgreso(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "progreso")
        self.doc = os.path.join(self.tmp.name, "examen.pdf")
        with open(self.doc, "wb") as f:
            f.write(b"contenido del examen")

    def test_lo_guardado_sobrevive_a_un_reinicio(self):
        p = P.Progreso(self.doc, self.dir)
        self.assertEqual(len(p), 0)
        p.guardar("k1", '{"preguntas": []}')
        p.guardar("k2", "otra respuesta con acentos: áéíóú ñ")
        nuevo = P.Progreso(self.doc, self.dir)                  # como al volver a abrir el programa
        self.assertEqual(len(nuevo), 2)
        self.assertEqual(nuevo.obtener("k2"), "otra respuesta con acentos: áéíóú ñ")
        self.assertIsNone(nuevo.obtener("no-existe"))
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])   # escritura atómica

    def test_cada_documento_tiene_su_progreso(self):
        a = P.Progreso(self.doc, self.dir)
        a.guardar("k", "a")
        otro = os.path.join(self.tmp.name, "otro.pdf")
        with open(otro, "wb") as f:
            f.write(b"otro contenido")
        self.assertEqual(len(P.Progreso(otro, self.dir)), 0)
        copia = os.path.join(self.tmp.name, "copia_renombrada.pdf")      # mismo contenido, otro nombre
        with open(copia, "wb") as f:
            f.write(b"contenido del examen")
        self.assertEqual(len(P.Progreso(copia, self.dir)), 1)

    def test_archivo_dañado_empieza_de_cero(self):
        p = P.Progreso(self.doc, self.dir)
        p.guardar("k", "a")
        with open(p.ruta, "w", encoding="utf-8") as f:
            f.write('{"respuestas": {"k": "a"')                         # JSON cortado
        self.assertEqual(len(P.Progreso(self.doc, self.dir)), 0)

    def test_borrar(self):
        p = P.Progreso(self.doc, self.dir)
        p.guardar("k", "a")
        p.borrar()
        self.assertEqual(len(P.Progreso(self.doc, self.dir)), 0)
        self.assertFalse(os.path.exists(p.ruta))

    def test_huella_de_la_consulta(self):
        base = P.clave_respuesta("prompt", ["aaa", "bbb"])
        self.assertEqual(base, P.clave_respuesta("prompt", ["aaa", "bbb"]))
        self.assertNotEqual(base, P.clave_respuesta("prompt distinto", ["aaa", "bbb"]))
        self.assertNotEqual(base, P.clave_respuesta("prompt", ["aaa", "bbc"]))
        self.assertNotEqual(base, P.clave_respuesta("prompt", ["aaa"]))

    def test_limpiar_antiguos(self):
        p = P.Progreso(self.doc, self.dir)
        p.guardar("k", "a")
        viejo = os.path.join(self.dir, "viejo.json")
        with open(viejo, "w") as f:
            f.write("{}")
        hace_40_dias = time.time() - 40 * 86400
        os.utime(viejo, (hace_40_dias, hace_40_dias))
        self.assertEqual(P.limpiar_antiguos(self.dir, dias=30), 1)
        self.assertFalse(os.path.exists(viejo))
        self.assertTrue(os.path.exists(p.ruta))
        self.assertEqual(P.limpiar_antiguos(os.path.join(self.tmp.name, "no-existe")), 0)


class TestLecturaGuardada(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "progreso")
        self.doc = os.path.join(self.tmp.name, "examen.pdf")
        with open(self.doc, "wb") as f:
            f.write(b"contenido del examen")

    def test_la_lectura_se_guarda_y_se_invalida_si_cambia_la_version_o_el_minimo(self):
        p = P.Progreso(self.doc, self.dir)
        self.assertIsNone(p.lectura(1, 80))
        self.assertFalse(p.tiene_lectura())
        p.guardar_lectura(1, 80, "[[PÁGINA 1]]\ntexto áé ñ", [2, 4], 4)
        nuevo = P.Progreso(self.doc, self.dir)                          # como al reabrir el programa
        self.assertTrue(nuevo.tiene_lectura())
        self.assertEqual(nuevo.lectura(1, 80), ("[[PÁGINA 1]]\ntexto áé ñ", [2, 4], 4))
        self.assertIsNone(nuevo.lectura(2, 80))                         # cambió la lógica de clasificación
        self.assertIsNone(nuevo.lectura(1, 50))                         # cambió el umbral de texto
        self.assertEqual(len(nuevo), 0)                                 # la lectura no cuenta como respuesta

    def test_guardar_respuestas_no_pierde_la_lectura_y_borrar_la_quita(self):
        p = P.Progreso(self.doc, self.dir)
        p.guardar_lectura(1, 80, "texto", [], 1)
        p.guardar("k", "respuesta")
        nuevo = P.Progreso(self.doc, self.dir)
        self.assertEqual(nuevo.lectura(1, 80), ("texto", [], 1))
        self.assertEqual(nuevo.obtener("k"), "respuesta")
        nuevo.borrar()
        self.assertFalse(P.Progreso(self.doc, self.dir).tiene_lectura())

    def test_el_hash_del_documento_se_expone(self):
        self.assertEqual(P.Progreso(self.doc, self.dir).hash, P.hash_archivo(self.doc))


class TestRescatarObjetos(unittest.TestCase):
    def test_respuesta_cortada_a_la_mitad(self):
        t = '{"preguntas": [{"pregunta": "a", "opciones": "A) x"}, {"pregunta": "b", "opciones": "A) y"}, {"pregunta": "c", "o'
        self.assertEqual([o["pregunta"] for o in X.rescatar_objetos(t)], ["a", "b"])

    def test_falta_una_coma_entre_objetos(self):
        t = '{"preguntas": [{"pregunta": "a"}\n   {"pregunta": "b"}, {"pregunta": "c"}]}'
        with self.assertRaises(ValueError):
            json.loads(t)
        self.assertEqual([o["pregunta"] for o in X.rescatar_objetos(t)], ["a", "b", "c"])

    def test_llaves_y_comillas_dentro_de_textos(self):
        t = r'{"preguntas": [{"pregunta": "usa { y } y \"comillas\"", "respuesta": "A"}, {"pregunta": "b"'
        r = X.rescatar_objetos(t)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["pregunta"], 'usa { y } y "comillas"')

    def test_sin_nada_rescatable(self):
        for t in ("no puedo ayudarte con eso", "", '{"preguntas": [', '{"otra_cosa": [{"x": 1}]}'):
            self.assertEqual(X.rescatar_objetos(t), [], t)

    def test_con_vallas_de_codigo_y_texto_extra(self):
        t = 'Aquí tienes:\n```json\n{"preguntas": [{"pregunta": "a"}, {"pregunta": "b"'
        self.assertEqual(len(X.rescatar_objetos(t)), 1)


class TestReintentoPorConexion(unittest.TestCase):
    def test_timeout_se_reintenta(self):
        esperas, llamadas = [], {"n": 0}

        def f():
            llamadas["n"] += 1
            if llamadas["n"] < 3:
                raise L.ErrorConexion("Read timed out (read timeout=90)")
            return "ok"
        self.assertEqual(L.con_reintentos(f, dormir=esperas.append), "ok")
        self.assertEqual(esperas, [5, 15])

    def test_timeout_persistente_termina_fallando(self):
        llamadas = {"n": 0}

        def f():
            llamadas["n"] += 1
            raise L.ErrorConexion("sin red")
        with self.assertRaises(L.ErrorConexion):
            L.con_reintentos(f, dormir=lambda s: None)
        self.assertEqual(llamadas["n"], 4)

    def test_contadores_de_fallos(self):
        f = L.Fallos()
        f.exito(); f.exito()
        f.registrar("a", "e")
        self.assertEqual((f.ok, f.fallidas), (2, 1))


if __name__ == "__main__":
    unittest.main()