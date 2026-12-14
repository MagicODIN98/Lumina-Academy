# tests/test_tutor.py — pruebas del tutor y de la capa de IA con servidores falsos
# Ejecutar desde la raíz:  python -m unittest discover -s tests -t . -v
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from fastapi.testclient import TestClient


class FakeIA(BaseHTTPRequestHandler):
    """Imita a Ollama (/api/chat, /api/tags) y a Groq/Gemini/Anthropic. Guarda lo que recibe."""
    registro = []          # [(ruta, headers, body)]
    modo_leccion = "ok"    # "ok" | "mal" | "mal_una_vez"
    modo_ollama = "normal"  # "normal" | "rechaza_think" | "solo_thinking"
    _mal_enviado = False

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/api/tags":
            self._json({"models": [{"name": "qwen3.5:4b"}, {"name": "qwen3.8:27b"}]})
        else:
            self._json({"error": "no"}, 404)

    def _texto_respuesta(self, prompt: str) -> str:
        if "Arma el temario" in prompt:
            return ('<think>pensando...</think>```json\n{"temas": [{"titulo": "Álgebra básica", "descripcion": "a", "puntos": ["Binomio al cuadrado", "Suma por diferencia", "Binomio al cuadrado", "Término común"]},'
                    '{"titulo": "Funciones", "descripcion": "b"},{"titulo": "Trigonometría", "descripcion": "c"},'
                    '{"titulo": "Álgebra básica", "descripcion": "duplicado"}]}\n```')
        if "Prepara una lección" in prompt:
            bien = ("## Objetivo\nx\n## Explicación\nLa fórmula es $x^2$.\n## Ejemplos resueltos\ne\n"
                    "## Errores comunes\nc\n## Resumen\nr")
            if FakeIA.modo_leccion == "mal":
                return "Texto sin estructura"
            if FakeIA.modo_leccion == "mal_una_vez" and not FakeIA._mal_enviado:
                FakeIA._mal_enviado = True
                return "Texto sin estructura"
            return "<think>razonando</think>" + bien
        return "Hola, soy el tutor."

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        FakeIA.registro.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        if self.path == "/api/chat":                                   # Ollama
            prompt = body["messages"][-1]["content"]
            if FakeIA.modo_ollama == "rechaza_think" and "think" in body:
                return self._json({"error": "\"qwen\" does not support thinking"}, 400)
            if FakeIA.modo_ollama == "solo_thinking":
                return self._json({"message": {"role": "assistant", "content": "", "thinking": "hmm..."}})
            self._json({"message": {"role": "assistant", "content": self._texto_respuesta(prompt)}})
        elif self.path.startswith("/groq"):                           # formato openai
            prompt = body["messages"][-1]["content"]
            self._json({"choices": [{"message": {"content": self._texto_respuesta(prompt)}}]})
        elif self.path.startswith("/gemini"):
            prompt = body["contents"][-1]["parts"][0]["text"]
            self._json({"candidates": [{"content": {"parts": [{"text": self._texto_respuesta(prompt)}]}}]})
        elif self.path.startswith("/anthropic"):
            prompt = body["messages"][-1]["content"]
            self._json({"content": [{"type": "text", "text": self._texto_respuesta(prompt)}]})
        else:
            self._json({"error": "ruta"}, 404)


class TestTutor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeIA)
        cls.puerto = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()

        os.environ["LOCAL_LLM_URL"] = f"http://127.0.0.1:{cls.puerto}"
        os.environ["LOCAL_LLM_FORMATO"] = "ollama"
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "LOCAL_LLM_MODEL", "LOCAL_LLM_THINK"):
            os.environ.pop(k, None)

        from backend import llm, tutor
        from backend.api import app
        cls.llm, cls.tutor = llm, tutor
        tutor.CACHE_DIR = cls.tmp.name
        cls.c = TestClient(app)
        cls.urls_orig = {k: v.get("url") for k, v in llm.PROVEEDORES.items()}
        for nombre in ("groq", "gemini", "anthropic"):
            llm.PROVEEDORES[nombre]["url"] = f"http://127.0.0.1:{cls.puerto}/{nombre}" + (
                "/{modelo}" if nombre == "gemini" else "")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.tmp.cleanup()

    def setUp(self):
        FakeIA.registro.clear()
        FakeIA.modo_leccion = "ok"
        FakeIA.modo_ollama = "normal"
        FakeIA._mal_enviado = False
        os.environ.pop("LOCAL_LLM_THINK", None)
        self.tutor._LLAMADAS.clear()
        for f in os.listdir(self.tmp.name):          # caché limpia en cada prueba
            import shutil
            shutil.rmtree(os.path.join(self.tmp.name, f), ignore_errors=True)
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "TUTOR_LIMITE_HORA"):
            os.environ.pop(k, None)

    def llamadas(self, ruta):
        return [r for r in FakeIA.registro if r[0] == ruta]

    # ── Utilidades de la capa de IA ──────────────────────────────────
    def test_limpieza_e_json(self):
        L = self.llm
        self.assertEqual(L.limpiar_respuesta("<think>x</think>hola"), "hola")
        self.assertEqual(L.limpiar_respuesta("hola<think>se cortó"), "hola")
        self.assertEqual(L.extraer_json('texto ```json\n{"a": 1}\n``` fin'), {"a": 1})
        self.assertEqual(L.extraer_json('<think>{"x":0}</think>[1,2]'), [1, 2])
        with self.assertRaises(ValueError):
            L.extraer_json("sin json")

    # ── Proveedores ──────────────────────────────────────────────────
    def test_proveedores(self):
        r = self.c.get("/tutor/proveedores").json()["proveedores"]
        por_id = {p["id"]: p for p in r}
        self.assertTrue(por_id["local"]["disponible"])
        self.assertEqual(por_id["local"]["modelos"], ["qwen3.5:4b", "qwen3.8:27b"])
        self.assertFalse(por_id["groq"]["disponible"])
        self.assertIn("GROQ_API_KEY", por_id["groq"]["motivo"])
        os.environ["GROQ_API_KEY"] = "gsk_prueba"
        r = self.c.get("/tutor/proveedores").json()["proveedores"]
        self.assertTrue({p["id"]: p for p in r}["groq"]["disponible"])

    def test_local_apagado(self):
        anterior = os.environ["LOCAL_LLM_URL"]
        os.environ["LOCAL_LLM_URL"] = "http://127.0.0.1:1"      # nadie escucha
        try:
            p = {x["id"]: x for x in self.c.get("/tutor/proveedores").json()["proveedores"]}["local"]
            self.assertFalse(p["disponible"])
            self.assertIn("Ollama", p["motivo"])
            r = self.c.post("/tutor/chat", json={"universidad": "UNAM", "proveedor": "local",
                            "mensajes": [{"rol": "usuario", "texto": "hola"}]})
            self.assertEqual(r.status_code, 503)
        finally:
            os.environ["LOCAL_LLM_URL"] = anterior

    # ── Materias y temario ───────────────────────────────────────────
    def test_materias(self):
        j = self.c.get("/tutor/materias", params={"universidad": "UNAM", "area": "FM"}).json()
        self.assertTrue(j["reglas_aplicadas"])
        self.assertEqual(j["materias"][0]["materia"], "Matemáticas")
        self.assertEqual(j["total_reactivos"], 120)
        self.assertFalse(self.c.get("/tutor/materias", params={"universidad": "UAM", "area": "CBI"}).json()["reglas_aplicadas"])

    def test_temario_y_cache(self):
        body = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "proveedor": "local"}
        j = self.c.post("/tutor/temario", json=body).json()
        self.assertEqual([t["titulo"] for t in j["temas"]], ["Álgebra básica", "Funciones", "Trigonometría"])  # sin duplicado
        self.assertEqual(j["temas"][0]["id"], "t01")
        self.assertEqual(j["temas"][0]["puntos"], ["Binomio al cuadrado", "Suma por diferencia", "Término común"])  # sin repetir
        self.assertEqual(j["temas"][1]["puntos"], [])                  # un modelo que no los da no rompe nada
        self.assertFalse(j["cache"])
        self.assertEqual(j["modelo"], "qwen3.5:4b")                  # primer modelo instalado
        j2 = self.c.post("/tutor/temario", json=body).json()
        self.assertTrue(j2["cache"])
        self.assertEqual(len(self.llamadas("/api/chat")), 1)          # la segunda salió de caché

    def test_temario_modelo_elegido(self):
        body = {"universidad": "UNAM", "area": "FM", "materia": "Física", "proveedor": "local", "modelo": "qwen3.8:27b"}
        self.assertEqual(self.c.post("/tutor/temario", json=body).json()["modelo"], "qwen3.8:27b")
        self.assertEqual(self.llamadas("/api/chat")[0][2]["model"], "qwen3.8:27b")

    def test_materia_invalida(self):
        r = self.c.post("/tutor/temario", json={"universidad": "UNAM", "area": "FM", "materia": "Cocina"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Matemáticas", r.json()["detail"])

    def test_modelo_con_caracteres_raros(self):
        r = self.c.post("/tutor/chat", json={"universidad": "UNAM", "proveedor": "local",
                        "modelo": "../../etc?x=1", "mensajes": [{"rol": "usuario", "texto": "hola"}]})
        self.assertEqual(r.status_code, 400)

    # ── Plan ─────────────────────────────────────────────────────────
    def test_plan(self):
        base = {"universidad": "UNAM", "area": "FM", "proveedor": "local"}
        p = self.c.post("/tutor/plan", json=base).json()
        self.assertEqual(len(p["faltan_temarios"]), len(p["materias"]))   # nada generado aún
        self.assertEqual(len(self.llamadas("/api/chat")), 0)              # el plan no gasta IA
        self.c.post("/tutor/temario", json={**base, "materia": "Matemáticas"})
        p = self.c.post("/tutor/plan", json=base).json()
        self.assertNotIn("Matemáticas", p["faltan_temarios"])
        self.assertEqual(p["total_temas"], 3)
        self.assertFalse(p["materias"][0]["temas"][0]["leccion_generada"])
        self.assertEqual(self.c.post("/tutor/plan", json={**base, "modo": "materia"}).status_code, 400)
        self.assertEqual(self.c.post("/tutor/plan", json={"universidad": "UAM", "area": "CBI"}).status_code, 400)

    # ── Lección ──────────────────────────────────────────────────────
    def test_leccion(self):
        body = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "tema": "Álgebra básica", "proveedor": "local"}
        j = self.c.post("/tutor/leccion", json=body).json()
        self.assertTrue(j["estructura_ok"])
        self.assertNotIn("think", j["markdown"].lower())
        self.assertEqual(set(j["secciones"]), {"Objetivo", "Explicación", "Ejemplos resueltos", "Errores comunes", "Resumen"})
        self.assertEqual(j["fuente"], "libre")
        self.assertTrue(j["practica"], "debe traer preguntas del dataset")
        self.assertTrue(all("respuesta" not in q and q.get("opciones") for q in j["practica"]))
        self.assertTrue(all(q["materia"] == "Matemáticas" for q in j["practica"]))
        # las preguntas se pueden verificar con el endpoint existente
        q = j["practica"][0]
        v = self.c.post("/verificar-respuestas", json={"respuestas": {q["id"]: "A"}}).json()
        self.assertEqual(v["total"], 1)
        self.assertTrue(self.c.post("/tutor/leccion", json=body).json()["cache"])
        self.assertEqual(len(self.llamadas("/api/chat")), 1)
        r = self.c.post("/tutor/leccion", json={**body, "regenerar": True}).json()
        self.assertFalse(r["cache"])
        self.assertEqual(len(self.llamadas("/api/chat")), 2)

    def test_practica_avisa_si_no_es_del_tema(self):
        body = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "proveedor": "local",
                "tema": "Zzz tema inexistente qwxy"}
        j = self.c.post("/tutor/leccion", json=body).json()
        self.assertTrue(j["practica"])                       # rellena con preguntas de la materia
        self.assertFalse(j["practica_por_tema"])
        self.assertIn("misma materia", j["practica_nota"])
        j = self.c.post("/tutor/leccion", json={**body, "practica": 0}).json()
        self.assertEqual(j["practica"], [])
        self.assertFalse(j["practica_por_tema"])

    def test_leccion_usa_los_puntos_del_temario(self):
        base = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "proveedor": "local", "practica": 0}
        self.c.post("/tutor/temario", json={**base, "materia": "Matemáticas"})
        FakeIA.registro.clear()
        j = self.c.post("/tutor/leccion", json={**base, "tema": "Álgebra básica"}).json()
        self.assertEqual(j["puntos"], ["Binomio al cuadrado", "Suma por diferencia", "Término común"])
        prompt = self.llamadas("/api/chat")[0][2]["messages"][-1]["content"]
        self.assertIn("EXACTAMENTE estos puntos", prompt)
        self.assertIn("Término común", prompt)
        # un tema sin puntos usa la instrucción general
        FakeIA.registro.clear()
        self.c.post("/tutor/leccion", json={**base, "tema": "Funciones"})
        self.assertNotIn("EXACTAMENTE estos puntos", self.llamadas("/api/chat")[0][2]["messages"][-1]["content"])

    def test_puntos_enviados_por_el_cliente_y_cache_aparte(self):
        base = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "tema": "Funciones",
                "proveedor": "local", "practica": 0}
        a = self.c.post("/tutor/leccion", json=base).json()
        b = self.c.post("/tutor/leccion", json={**base, "puntos": ["Dominio", "Rango"]}).json()
        self.assertFalse(b["cache"])                      # otros puntos = otra lección
        self.assertEqual(b["puntos"], ["Dominio", "Rango"])
        self.assertTrue(self.c.post("/tutor/leccion", json={**base, "puntos": ["Dominio", "Rango"]}).json()["cache"])
        self.assertTrue(self.c.post("/tutor/leccion", json=base).json()["cache"])

    def test_leccion_reintenta_si_ignora_estructura(self):
        FakeIA.modo_leccion = "mal_una_vez"
        body = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "tema": "Funciones", "proveedor": "local", "practica": 0}
        j = self.c.post("/tutor/leccion", json=body).json()
        self.assertTrue(j["estructura_ok"])
        self.assertEqual(len(self.llamadas("/api/chat")), 2)

    def test_leccion_mal_formada_no_se_guarda(self):
        FakeIA.modo_leccion = "mal"
        body = {"universidad": "UNAM", "area": "FM", "materia": "Matemáticas", "tema": "Funciones", "proveedor": "local", "practica": 0}
        j = self.c.post("/tutor/leccion", json=body).json()
        self.assertFalse(j["estructura_ok"])
        self.assertFalse(self.c.post("/tutor/leccion", json=body).json()["cache"])

    def test_tema_suelto_sin_reglas(self):
        j = self.c.post("/tutor/leccion", json={"universidad": "UAM", "area": "CBI", "materia": "Cálculo",
                        "tema": "Derivadas", "proveedor": "local"}).json()
        self.assertTrue(j["estructura_ok"])
        self.assertEqual(j["practica"], [])                       # no hay preguntas de UAM

    # ── Chat ─────────────────────────────────────────────────────────
    def test_chat(self):
        msgs = [{"rol": "asistente", "texto": "bienvenida"}] + [
            {"rol": "usuario" if i % 2 == 0 else "asistente", "texto": f"m{i}"} for i in range(20)] + [
            {"rol": "usuario", "texto": "¿y si x es negativo?"}]
        j = self.c.post("/tutor/chat", json={"universidad": "UNAM", "area": "FM", "materia": "Física",
                        "tema": "Cinemática", "proveedor": "local", "mensajes": msgs}).json()
        self.assertEqual(j["respuesta"], "Hola, soy el tutor.")
        enviado = self.llamadas("/api/chat")[0][2]["messages"]
        self.assertEqual(enviado[0]["role"], "system")
        self.assertIn("Cinemática", enviado[0]["content"])
        self.assertEqual(enviado[1]["role"], "user")               # el historial abre con el alumno
        self.assertLessEqual(len(enviado), 1 + 12)
        self.assertEqual(enviado[-1]["content"], "¿y si x es negativo?")

    def test_chat_ultimo_mensaje_del_tutor(self):
        r = self.c.post("/tutor/chat", json={"universidad": "UNAM", "proveedor": "local",
                        "mensajes": [{"rol": "usuario", "texto": "a"}, {"rol": "asistente", "texto": "b"}]})
        self.assertEqual(r.status_code, 400)

    # ── Razonamiento de los modelos locales ──────────────────────────
    PETICION_CHAT = {"universidad": "UNAM", "proveedor": "local", "mensajes": [{"rol": "usuario", "texto": "hola"}]}

    def test_think_apagado_por_defecto(self):
        self.assertEqual(self.c.post("/tutor/chat", json=self.PETICION_CHAT).status_code, 200)
        self.assertIs(self.llamadas("/api/chat")[0][2]["think"], False)

    def test_think_se_puede_activar(self):
        os.environ["LOCAL_LLM_THINK"] = "true"
        self.c.post("/tutor/chat", json=self.PETICION_CHAT)
        self.assertIs(self.llamadas("/api/chat")[0][2]["think"], True)

    def test_modelo_sin_soporte_de_think_reintenta(self):
        FakeIA.modo_ollama = "rechaza_think"
        r = self.c.post("/tutor/chat", json=self.PETICION_CHAT)
        self.assertEqual(r.status_code, 200)
        envios = self.llamadas("/api/chat")
        self.assertEqual(len(envios), 2)
        self.assertNotIn("think", envios[1][2])

    def test_respuesta_vacia_por_razonamiento_da_error_claro(self):
        FakeIA.modo_ollama = "solo_thinking"
        r = self.c.post("/tutor/chat", json=self.PETICION_CHAT)
        self.assertEqual(r.status_code, 502)
        self.assertIn("razonando", r.json()["detail"])

    # ── Proveedores en la nube ───────────────────────────────────────
    def test_falta_clave(self):
        r = self.c.post("/tutor/chat", json={"universidad": "UNAM", "proveedor": "groq",
                        "mensajes": [{"rol": "usuario", "texto": "hola"}]})
        self.assertEqual(r.status_code, 503)
        self.assertIn("GROQ_API_KEY", r.json()["detail"])

    def test_formatos_nube(self):
        os.environ.update({"GROQ_API_KEY": "gsk_SECRETA", "GEMINI_API_KEY": "gem_SECRETA", "ANTHROPIC_API_KEY": "ant_SECRETA"})
        for prov in ("groq", "gemini", "anthropic"):
            r = self.c.post("/tutor/chat", json={"universidad": "UNAM", "area": "FM", "proveedor": prov,
                            "mensajes": [{"rol": "usuario", "texto": "hola"}]})
            self.assertEqual(r.status_code, 200, (prov, r.text))
            self.assertEqual(r.json()["respuesta"], "Hola, soy el tutor.")
        (_, h, b), = self.llamadas("/groq")
        self.assertEqual(h["authorization"], "Bearer gsk_SECRETA")
        self.assertEqual(b["messages"][0]["role"], "system")
        self.assertEqual(b["reasoning_effort"], "low")                 # gpt-oss: igual que creador_dataset
        (ruta, h, b), = [x for x in FakeIA.registro if x[0].startswith("/gemini")]
        self.assertEqual(h["x-goog-api-key"], "gem_SECRETA")
        self.assertNotIn("key=", ruta)                                  # la clave no viaja en la URL
        self.assertIn("systemInstruction", b)
        self.assertEqual(b["contents"][0]["role"], "user")
        (_, h, b), = self.llamadas("/anthropic")
        self.assertEqual(h["x-api-key"], "ant_SECRETA")
        self.assertIn("system", b)

    def test_error_no_filtra_la_clave(self):
        os.environ["GROQ_API_KEY"] = "gsk_SECRETA"
        self.llm.PROVEEDORES["groq"]["url"] = f"http://127.0.0.1:{self.puerto}/ruta_inexistente"
        try:
            r = self.c.post("/tutor/chat", json={"universidad": "UNAM", "proveedor": "groq",
                            "mensajes": [{"rol": "usuario", "texto": "hola"}]})
            self.assertEqual(r.status_code, 502)
            self.assertNotIn("gsk_SECRETA", r.text)
        finally:
            self.llm.PROVEEDORES["groq"]["url"] = f"http://127.0.0.1:{self.puerto}/groq"

    def test_limite_de_uso(self):
        os.environ.update({"GROQ_API_KEY": "gsk_x", "TUTOR_LIMITE_HORA": "2"})
        peticion = {"universidad": "UNAM", "proveedor": "groq", "mensajes": [{"rol": "usuario", "texto": "hola"}]}
        self.assertEqual(self.c.post("/tutor/chat", json=peticion).status_code, 200)
        self.assertEqual(self.c.post("/tutor/chat", json=peticion).status_code, 200)
        self.assertEqual(self.c.post("/tutor/chat", json=peticion).status_code, 429)
        local = {**peticion, "proveedor": "local"}                      # la IA local no cuenta
        for _ in range(4):
            self.assertEqual(self.c.post("/tutor/chat", json=local).status_code, 200)


if __name__ == "__main__":
    unittest.main()