"""v0.2 features: file context, budgets, cache, planning, retries, streaming, models, Keychain."""
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import orkestr as o  # noqa: E402

STATE = {"flaky_left": 0, "hits": 0}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, payload, ctype="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            return self._send(200, {"data": [{"id": "zeta"}, {"id": "alfa"}]})
        if self.path.startswith("/v1beta/models"):
            return self._send(200, {"models": [
                {"name": "models/g-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}]})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        STATE["hits"] += 1
        if self.path.startswith("/flaky"):
            if STATE["flaky_left"] > 0:
                STATE["flaky_left"] -= 1
                return self._send(503, {"error": "band"})
            return self._send(200, {"choices": [{"message": {"content": "keyin-ishladi"}}],
                                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        if self.path.endswith("/chat/completions") and body.get("stream"):
            ev = ['data: {"choices":[{"delta":{"content":"Sa"}}]}\n\n',
                  'data: {"choices":[{"delta":{"content":"lom"}}]}\n\n',
                  'data: {"choices":[],"usage":{"prompt_tokens":4,"completion_tokens":2}}\n\n',
                  'data: [DONE]\n\n']
            return self._send(200, "".join(ev).encode(), "text/event-stream")
        if ":streamGenerateContent" in self.path:
            ev = ['data: {"candidates":[{"content":{"parts":[{"text":"gem"}]}}]}\n\n',
                  'data: {"candidates":[{"content":{"parts":[{"text":"ini","thought":false}]}}],'
                  '"usageMetadata":{"promptTokenCount":6,"candidatesTokenCount":3}}\n\n']
            return self._send(200, "".join(ev).encode(), "text/event-stream")
        if self.path.endswith("/messages") and body.get("stream"):
            ev = ['event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":8}}}\n\n',
                  'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"cla"}}\n\n',
                  'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"ude"}}\n\n',
                  'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":5}}\n\n']
            return self._send(200, "".join(ev).encode(), "text/event-stream")
        self._send(404, {"error": "missing"})


def fake_cfg(providers, tiers):
    cfg = o.demo_config()
    cfg["providers"] = providers
    cfg["tiers"] = tiers
    cfg["retry_delay"] = 0
    return cfg


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = tempfile.TemporaryDirectory()  # outside ORKESTR_HOME (which is treated as sensitive)
        os.environ["ORKESTR_HOME"] = self.tmp.name
        o._SECRETS.clear()
        o.reset_cooldowns()
        o.set_run_budget(0)
        o._kc_cache.clear()

    def tearDown(self):
        self.tmp.cleanup()
        self.work.cleanup()
        os.environ.pop("ORKESTR_HOME", None)


class FileContextTests(Base):
    def test_inline_reference_expands_and_keeps_handles(self):
        f = Path(self.work.name) / "main.py"
        f.write_text("print('hello')\n", encoding="utf-8")
        text, files = o.expand_file_refs("Tushuntir @%s, rahmat @ali" % f)
        self.assertEqual(files, ["main.py"])
        self.assertIn("=== FILE: main.py ===", text)
        self.assertIn("print('hello')", text)
        self.assertIn("@ali", text)  # not a file reference; unchanged
        same, none = o.expand_file_refs("yozing: ali@example.com")
        self.assertEqual((same, none), ("yozing: ali@example.com", []))

    def test_sensitive_binary_and_big_files_are_refused(self):
        d = Path(self.work.name)
        env = d / ".env"
        env.write_text("KEY=1", encoding="utf-8")
        with self.assertRaises(o.ContextError):
            o.expand_file_refs("@%s" % env)
        pem = d / "x.pem"
        pem.write_text("zzz", encoding="utf-8")
        with self.assertRaises(o.ContextError):
            o.attach_files("q", [str(pem)])
        keys = o.keys_path()
        o.write_keys_file({"A": "b"})
        with self.assertRaises(o.ContextError):
            o.attach_files("q", [str(keys)])
        b = d / "bin.dat"
        b.write_bytes(b"\x00\x01\x02")
        with self.assertRaises(o.ContextError):
            o.attach_files("q", [str(b)])
        big = d / "big.txt"
        big.write_text("x" * 3000, encoding="utf-8")
        with self.assertRaises(o.ContextError):
            o.attach_files("q", [str(big)], max_kb=1)
        with self.assertRaises(o.ContextError):
            o.attach_files("q", [str(d / "yo'q.txt")])

    def test_task_with_file_reaches_provider(self):
        f = Path(self.work.name) / "kod.py"
        f.write_text("x = 42\n", encoding="utf-8")
        cfg = fake_cfg({"d": {"kind": "fake", "behavior": "echo"}}, {"easy": ["d"], "hard": ["d"], "review": ["d"]})
        reg = o.build_registry(cfg)
        res = o.execute_task(1, o.parse_task("Izohla @%s" % f, reg), reg, cfg, False)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["files"], ["kod.py"])
        self.assertIn("Izohla kod.py", res["answer"])


class BudgetTests(Base):
    def _cfg(self):
        return fake_cfg({"d": {"kind": "fake", "behavior": "echo"}}, {"easy": ["d"], "hard": ["d"], "review": ["d"]})

    def test_run_budget_skips_remaining_tasks(self):
        cfg = self._cfg()
        reg = o.build_registry(cfg)
        o.set_run_budget(10)
        rs = o.run_tasks(["~first question with a little more detail", "~second", "~third"], reg, cfg, 1, False)
        self.assertEqual([r["status"] for r in rs], ["ok", "skipped", "skipped"])
        self.assertIn("budget", rs[1]["answer"])

    def test_daily_limit_and_ledger(self):
        o.record_usage("gemini", 100, 50)
        o.record_usage("gemini", 10, 5)
        self.assertEqual(o.today_tokens(), 165)
        cfg = self._cfg()
        cfg["daily_token_limit"] = 165
        self.assertIn("Daily", o.over_budget(cfg))
        cfg["daily_token_limit"] = 1000
        self.assertIsNone(o.over_budget(cfg))

    def test_fake_provider_not_written_to_ledger_but_real_kinds_are(self):
        cfg = self._cfg()
        reg = o.build_registry(cfg)
        o.call_chain([reg["d"]], "s", [{"role": "user", "content": "x"}], 5)
        self.assertEqual(o.today_tokens(), 0)
        real = o.Provider("r", {"kind": "openai", "model": "m"})
        o._account(real, o.Reply("t", 3, 4))
        self.assertEqual(o.today_tokens(), 7)

    def test_price_cost_and_usage_command(self):
        self.assertIsNone(o.price_cost({}, "x", 10, 10))
        self.assertAlmostEqual(o.price_cost({"x": [1.0, 2.0]}, "x", 1_000_000, 500_000), 2.0)
        o.record_usage("x", 1_000_000, 500_000)
        cfg = self._cfg()
        cfg["prices"] = {"x": [1.0, 2.0]}
        buf = io.StringIO()
        with redirect_stdout(buf):
            o.cmd_usage(None, cfg, {})
        self.assertIn("$2.0000", buf.getvalue())


class CacheRetryTests(Base):
    def test_cache_hit_avoids_second_call(self):
        cfg = fake_cfg({"d": {"kind": "fake", "behavior": "echo"}}, {"easy": ["d"], "hard": ["d"], "review": ["d"]})
        cfg["cache"] = True
        reg = o.build_registry(cfg)
        r1 = o.execute_task(1, o.parse_task("~same question", reg), reg, cfg, False)
        r2 = o.execute_task(2, o.parse_task("~same question", reg), reg, cfg, False)
        self.assertEqual(reg["d"].calls, 1)
        self.assertTrue(r2["cached"])
        self.assertEqual(r1["answer"], r2["answer"])
        self.assertEqual(o.cache_clear(), 1)

    def test_flaky_provider_retried_then_ok(self):
        cfg = fake_cfg({"f": {"kind": "fake", "behavior": "flaky", "fail_times": 2}}, {"easy": ["f"], "hard": ["f"], "review": ["f"]})
        reg = o.build_registry(cfg)
        reply, p, attempts, _ = o.call_chain([reg["f"]], "s", [{"role": "user", "content": "x"}], 5, 60, retries=2, retry_delay=0)
        self.assertEqual(reg["f"].calls, 3)
        self.assertEqual(attempts, [])

    def test_no_retry_for_429_or_when_retries_exhausted(self):
        cfg = fake_cfg({"r": {"kind": "fake", "behavior": "ratelimit"},
                        "f": {"kind": "fake", "behavior": "flaky", "fail_times": 9}},
                       {"easy": ["r", "f"], "hard": [], "review": []})
        reg = o.build_registry(cfg)
        with self.assertRaises(o.AllFailed):
            o.call_chain([reg["r"], reg["f"]], "s", [{"role": "user", "content": "x"}], 5, 60, retries=2, retry_delay=0)
        self.assertEqual(reg["r"].calls, 1)
        self.assertEqual(reg["f"].calls, 3)
        self.assertTrue(o.cooling("r"))


class PlanSmartTests(Base):
    def test_parse_plan_cleans_numbering_and_fences(self):
        txt = "```\n1. !Analyze the architecture\n- ~Make a list\n2) Simple task\n\n---\n# heading\n```"
        self.assertEqual(o.parse_plan(txt, 8), ["!Analyze the architecture", "~Make a list", "Simple task"])
        self.assertEqual(len(o.parse_plan("a\nb\nc", 2)), 2)

    def test_plan_command_writes_tasks_and_refuses_overwrite(self):
        os.chdir(self.work.name)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = o.main(["plan", "build", "a", "website", "--demo", "--out", "t.txt"])
        self.assertEqual(rc, 0)
        self.assertTrue(Path("t.txt").read_text(encoding="utf-8").startswith("# Plan: build a website"))
        self.assertEqual(len(o.read_tasks("t.txt")), 1)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(o.main(["plan", "x", "--demo", "--out", "t.txt"]), 2)

    def test_smart_classify_upgrades_short_easy_task(self):
        cfg = fake_cfg({"cheap": {"kind": "fake", "behavior": "fixed", "reply": "HARD"},
                        "strong": {"kind": "fake", "behavior": "echo"}},
                       {"easy": ["cheap"], "hard": ["strong"], "review": ["strong"]})
        cfg["smart_classify"] = True
        reg = o.build_registry(cfg)
        res = o.execute_task(1, o.parse_task("short question", reg), reg, cfg, False)
        self.assertEqual((res["tier"], res["provider"]), ("hard", "strong"))
        res = o.execute_task(2, o.parse_task("~short question", reg), reg, cfg, False)  # explicit marker: do not change it
        self.assertEqual(res["tier"], "easy")


class HttpTests(Base):
    @classmethod
    def setUpClass(cls):
        try:
            cls.srv = HTTPServer(("127.0.0.1", 0), H)
        except OSError as exc:
            raise unittest.SkipTest("mahalliy HTTP server ochilmadi: %s" % exc)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def collect(self, prov):
        out = o.Reply("")
        chunks = list(prov.stream("s", [{"role": "user", "content": "x"}], 5, out))
        return chunks, out

    def test_openai_stream(self):
        chunks, out = self.collect(o.Provider("a", {"kind": "openai", "base_url": self.base + "/v1", "model": "m"}))
        self.assertEqual(("".join(chunks), out.tin, out.tout), ("Salom", 4, 2))

    def test_gemini_stream(self):
        chunks, out = self.collect(o.Provider("g", {"kind": "gemini", "base_url": self.base + "/v1beta", "model": "m"}))
        self.assertEqual(("".join(chunks), out.tin, out.tout), ("gemini", 6, 3))

    def test_anthropic_stream(self):
        chunks, out = self.collect(o.Provider("c", {"kind": "anthropic", "base_url": self.base + "/v1", "model": "m"}))
        self.assertEqual(("".join(chunks), out.tin, out.tout), ("claude", 8, 5))

    def test_stream_chain_fallback_before_first_chunk(self):
        cfg = fake_cfg({"bad": {"kind": "fake", "behavior": "fail"}, "ok": {"kind": "fake", "behavior": "echo"}},
                       {"easy": ["bad", "ok"], "hard": [], "review": []})
        reg = o.build_registry(cfg)
        got = []
        reply, p, attempts, _ = o.stream_chain([reg["bad"], reg["ok"]], "s", [{"role": "user", "content": "hello"}],
                                               5, 60, 0, 0, got.append)
        self.assertEqual(p.name, "ok")
        self.assertEqual("".join(got).strip(), reply.text)
        self.assertEqual(attempts[0][0], "bad")

    def test_ask_stream_prints_once(self):
        cfg = fake_cfg({"d": {"kind": "fake", "behavior": "echo"}}, {"easy": ["d"], "hard": ["d"], "review": ["d"]})
        reg = o.build_registry(cfg)
        args = o.build_parser().parse_args(["ask", "hello", "--stream"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = o.cmd_ask(args, cfg, reg)
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().count("[d] hello"), 1)

    def test_transient_http_error_retried_over_real_http(self):
        STATE["flaky_left"] = 2
        p = o.Provider("fl", {"kind": "openai", "base_url": self.base + "/flaky", "model": "m"})
        reply, _, _, _ = o.call_chain([p], "s", [{"role": "user", "content": "x"}], 5, 60, retries=2, retry_delay=0)
        self.assertEqual(reply.text, "keyin-ishladi")

    def test_list_models(self):
        p = o.Provider("a", {"kind": "openai", "base_url": self.base + "/v1", "model": "m"})
        self.assertEqual(p.list_models(5), ["alfa", "zeta"])
        g = o.Provider("g", {"kind": "gemini", "base_url": self.base + "/v1beta", "model": "m"})
        self.assertEqual(g.list_models(5), ["g-flash"])  # embedContent models are excluded

    def test_explain_error_hints(self):
        self.assertIn("models", o.explain_error(o.ProviderError("x", status=404)))
        self.assertIn("keys set", o.explain_error(o.ProviderError("x", status=401)))
        self.assertEqual(o.explain_error(o.ProviderError("x")), "")


class KeychainTests(Base):
    def test_get_key_order_env_then_keychain_then_file(self):
        o.write_keys_file({"K_TEST": "from-file-123456"})
        with mock.patch.object(o, "keychain_ok", return_value=True), \
                mock.patch.object(o.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="from-keychain-1234\n")
            self.assertEqual(o.get_key("K_TEST"), "from-keychain-1234")
            run.assert_called_once()
            args = run.call_args[0][0]
            self.assertEqual(args[:2], ["security", "find-generic-password"])
            os.environ["K_TEST"] = "from-env-12345678"
            try:
                self.assertEqual(o.get_key("K_TEST"), "from-env-12345678")
            finally:
                os.environ.pop("K_TEST")

    def test_keychain_set_never_puts_secret_in_argv(self):
        with mock.patch.object(o.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertTrue(o.keychain_set("GEMINI_API_KEY"))
            argv = run.call_args[0][0]
            self.assertEqual(argv[-1], "-w")  # final -w makes macOS prompt interactively

    def test_not_macos_means_no_keychain(self):
        with mock.patch.object(o.sys, "platform", "linux"):
            self.assertFalse(o.keychain_ok())
            self.assertIsNone(o.keychain_get("X"))


if __name__ == "__main__":
    unittest.main()
