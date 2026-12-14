# tests/test_llm_vision.py — la capa de IA adjunta imágenes en el formato de cada proveedor
import json, os, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer


class Grabador(BaseHTTPRequestHandler):
    registro = []
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Grabador.registro.append((self.path, body))
        if self.path == "/api/chat":
            out = {"message": {"content": "texto leído"}}
        elif self.path.startswith("/gemini"):
            out = {"candidates": [{"content": {"parts": [{"text": "texto leído"}]}}]}
        elif self.path.startswith("/anthropic"):
            out = {"content": [{"type": "text", "text": "texto leído"}]}
        else:
            out = {"choices": [{"message": {"content": "texto leído"}}]}
        raw = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)


class TestVision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Grabador)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        from backend import llm
        cls.llm = llm
        for n in ("groq", "gemini", "anthropic"):
            llm.PROVEEDORES[n]["url"] = f"http://127.0.0.1:{cls.port}/{n}" + ("/{modelo}" if n == "gemini" else "")
        os.environ.update({"GROQ_API_KEY": "k", "GEMINI_API_KEY": "k", "ANTHROPIC_API_KEY": "k",
                           "LOCAL_LLM_URL": f"http://127.0.0.1:{cls.port}", "LOCAL_LLM_MODEL": "gemma4:12b"})
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self): Grabador.registro.clear()

    IMG = [{"mime": "image/jpeg", "b64": "QUJD"}]
    MSG = [{"rol": "usuario", "texto": "Transcribe la página"}]

    def cuerpo(self): return Grabador.registro[-1][1]

    def test_ollama(self):
        os.environ["LOCAL_LLM_FORMATO"] = "ollama"
        r = self.llm.completar(self.MSG, "local", imagenes=self.IMG)
        self.assertEqual(r["texto"], "texto leído")
        self.assertEqual(self.cuerpo()["messages"][-1]["images"], ["QUJD"])

    def test_local_openai(self):
        os.environ["LOCAL_LLM_FORMATO"] = "openai"
        try:
            self.llm.completar(self.MSG, "local", imagenes=self.IMG)
        finally:
            os.environ["LOCAL_LLM_FORMATO"] = "ollama"
        c = self.cuerpo()["messages"][-1]["content"]
        self.assertEqual(c[1]["image_url"]["url"], "data:image/jpeg;base64,QUJD")

    def test_groq(self):
        self.llm.completar(self.MSG, "groq", imagenes=self.IMG)
        c = self.cuerpo()["messages"][-1]["content"]
        self.assertEqual(c[0], {"type": "text", "text": "Transcribe la página"})
        self.assertTrue(c[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_gemini(self):
        self.llm.completar(self.MSG, "gemini", imagenes=self.IMG)
        partes = self.cuerpo()["contents"][-1]["parts"]
        self.assertEqual(partes[1], {"inline_data": {"mime_type": "image/jpeg", "data": "QUJD"}})

    def test_anthropic(self):
        self.llm.completar(self.MSG, "anthropic", imagenes=self.IMG)
        c = self.cuerpo()["messages"][-1]["content"]
        self.assertEqual(c[0]["source"], {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"})
        self.assertEqual(c[1], {"type": "text", "text": "Transcribe la página"})

    def test_sin_imagenes_no_cambia_nada(self):
        self.llm.completar(self.MSG, "groq")
        self.assertEqual(self.cuerpo()["messages"][-1]["content"], "Transcribe la página")

    def test_imagen_invalida(self):
        for malas in ([{"mime": "application/pdf", "b64": "x"}], [{"mime": "image/png"}], ["suelto"]):
            with self.assertRaises(self.llm.LLMError) as cm:
                self.llm.completar(self.MSG, "local", imagenes=malas)
            self.assertEqual(cm.exception.codigo, 400)
        with self.assertRaises(self.llm.LLMError):
            self.llm.completar([{"rol": "asistente", "texto": "x"}], "local", imagenes=self.IMG)


if __name__ == "__main__":
    unittest.main()