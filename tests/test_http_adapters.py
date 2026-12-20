"""Haqiqiy HTTP adapterlarni mahalliy soxta server bilan sinash (internet va kalit kerak emas)."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import orkestr as o  # noqa: E402

SEEN = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        code, payload = 200, {}
        if self.path.endswith("/chat/completions"):
            if self.headers.get("Authorization") == "Bearer limit-key-12345":
                code, payload = 429, {"error": "rate limit"}
            else:
                payload = {"choices": [{"message": {"content": "openai-javob"}}],
                           "usage": {"prompt_tokens": 5, "completion_tokens": 3}}
        elif ":generateContent" in self.path:
            payload = {"candidates": [{"content": {"parts": [{"text": "fikr", "thought": True},
                                                              {"text": "gemini-javob"}]}}],
                       "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 4}}
        elif self.path.endswith("/messages"):
            payload = {"content": [{"type": "text", "text": "claude-javob"}],
                       "usage": {"input_tokens": 9, "output_tokens": 2}}
        else:
            code, payload = 404, {"error": "yo'q"}
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.srv = HTTPServer(("127.0.0.1", 0), Handler)
        except OSError as exc:
            raise unittest.SkipTest("mahalliy HTTP server ochilmadi: %s" % exc)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ORKESTR_HOME"] = self.tmp.name
        o._SECRETS.clear()
        o.reset_cooldowns()
        SEEN.clear()
        self.base = "http://127.0.0.1:%d" % self.port

    def tearDown(self):
        self.tmp.cleanup()
        for k in ("T_OPENAI", "T_GEMINI", "T_ANTH"):
            os.environ.pop(k, None)

    def test_openai_kind(self):
        os.environ["T_OPENAI"] = "good-key-12345"
        p = o.Provider("x", {"kind": "openai", "base_url": self.base + "/v1", "key_env": "T_OPENAI", "model": "m"})
        r = p.complete("sys", [{"role": "user", "content": "salom"}])
        self.assertEqual((r.text, r.tin, r.tout), ("openai-javob", 5, 3))
        path, headers, body = SEEN[-1]
        self.assertEqual(headers["authorization"], "Bearer good-key-12345")
        self.assertEqual(body["messages"][0], {"role": "system", "content": "sys"})

    def test_gemini_kind_skips_thoughts_and_uses_header_key(self):
        os.environ["T_GEMINI"] = "gem-key-12345"
        p = o.Provider("g", {"kind": "gemini", "base_url": self.base + "/v1beta", "key_env": "T_GEMINI", "model": "gm"})
        r = p.complete("sys", [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                               {"role": "user", "content": "c"}])
        self.assertEqual(r.text, "gemini-javob")
        path, headers, body = SEEN[-1]
        self.assertNotIn("gem-key-12345", path)  # kalit URL'da emas
        self.assertEqual(headers["x-goog-api-key"], "gem-key-12345")
        self.assertEqual([c["role"] for c in body["contents"]], ["user", "model", "user"])
        self.assertIn("systemInstruction", body)

    def test_anthropic_kind(self):
        os.environ["T_ANTH"] = "ant-key-12345"
        p = o.Provider("a", {"kind": "anthropic", "base_url": self.base + "/v1", "key_env": "T_ANTH", "model": "cm"})
        r = p.complete("sys", [{"role": "user", "content": "salom"}])
        self.assertEqual((r.text, r.tin, r.tout), ("claude-javob", 9, 2))
        _, headers, body = SEEN[-1]
        self.assertEqual(headers["x-api-key"], "ant-key-12345")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertEqual(body["system"], "sys")
        self.assertIn("max_tokens", body)

    def test_429_sets_cooldown_and_error_redacts_key(self):
        os.environ["T_OPENAI"] = "limit-key-12345"
        cfg = {"providers": {"lim": {"kind": "openai", "base_url": self.base + "/v1",
                                     "key_env": "T_OPENAI", "model": "m"},
                             "ok": {"kind": "fake"}}}
        reg = {n: o.Provider(n, c) for n, c in cfg["providers"].items()}
        reply, p, attempts, _ = o.call_chain([reg["lim"], reg["ok"]], "s",
                                             [{"role": "user", "content": "x"}], 5, 60)
        self.assertEqual(p.name, "ok")
        self.assertEqual(attempts[0][0], "lim")
        self.assertTrue(o.cooling("lim"))
        self.assertNotIn("limit-key-12345", attempts[0][1])

    def test_network_error_is_provider_error(self):
        p = o.Provider("dead", {"kind": "openai", "base_url": "http://127.0.0.1:1/v1", "model": "m"})
        with self.assertRaises(o.ProviderError):
            p.complete("s", [{"role": "user", "content": "x"}], timeout=3)


if __name__ == "__main__":
    unittest.main()
