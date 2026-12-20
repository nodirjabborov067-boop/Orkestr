import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import orkestr as o  # noqa: E402


def make_cfg(providers, tiers):
    cfg = o.demo_config()
    cfg["providers"] = providers
    cfg["tiers"] = tiers
    cfg["cooldown"] = 60
    cfg["retry_delay"] = 0
    return cfg


class OrkestrTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ORKESTR_HOME"] = self.tmp.name
        for k in ("TEST_KEY_A",):
            os.environ.pop(k, None)
        o._SECRETS.clear()
        o.reset_cooldowns()

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("ORKESTR_HOME", None)

    # ---- yo'naltirish ----
    def test_classify(self):
        self.assertEqual(o.classify("2+2 nechi?"), "easy")
        self.assertEqual(o.classify("Bu kodni tahlil qil"), "hard")
        self.assertEqual(o.classify("x" * 300), "hard")

    def test_parse_task_prefixes(self):
        reg = {"gemini": object(), "groq": object()}
        t = o.parse_task("!gemini: murakkab narsa", reg)
        self.assertEqual((t["tier"], t["forced"], t["text"]), ("hard", "gemini", "murakkab narsa"))
        t = o.parse_task("~oddiy savol", reg)
        self.assertEqual((t["tier"], t["forced"]), ("easy", None))
        t = o.parse_task("Mac'da: nima qilish kerak", reg)  # 'Mac'da' provayder emas
        self.assertIsNone(t["forced"])

    def test_chain_skips_providers_without_key(self):
        cfg = make_cfg(
            {"a": {"kind": "fake", "key_env": "TEST_KEY_A"}, "b": {"kind": "fake"}},
            {"easy": ["a", "b"], "hard": ["b"], "review": ["b"]},
        )
        reg = o.build_registry(cfg)
        chain = o.chain_for({"tier": "easy", "forced": None}, reg, cfg)
        self.assertEqual([p.name for p in chain], ["b"])
        os.environ["TEST_KEY_A"] = "kalit-12345678"
        chain = o.chain_for({"tier": "easy", "forced": None}, reg, cfg)
        self.assertEqual([p.name for p in chain], ["a", "b"])
        os.environ.pop("TEST_KEY_A")

    # ---- fallback and rate limits ----
    def test_fallback_on_error_and_ratelimit(self):
        cfg = make_cfg(
            {"bad": {"kind": "fake", "behavior": "fail"},
             "rl": {"kind": "fake", "behavior": "ratelimit"},
             "good": {"kind": "fake", "behavior": "echo"}},
            {"easy": ["bad", "rl", "good"], "hard": ["good"], "review": ["good"]},
        )
        reg = o.build_registry(cfg)
        chain = o.chain_for({"tier": "easy", "forced": None}, reg, cfg)
        reply, p, attempts, _ = o.call_chain(chain, "s", [{"role": "user", "content": "salom"}], 5, 60)
        self.assertEqual(p.name, "good")
        self.assertEqual([a[0] for a in attempts], ["bad", "rl"])
        self.assertTrue(o.cooling("rl"))
        # rate-limited provider is skipped on the second call
        _, _, attempts2, _ = o.call_chain(chain, "s", [{"role": "user", "content": "x"}], 5, 60)
        self.assertIn(("rl", "limitdan dam olmoqda"), attempts2)

    def test_all_failed(self):
        cfg = make_cfg({"bad": {"kind": "fake", "behavior": "fail"}},
                       {"easy": ["bad"], "hard": [], "review": []})
        reg = o.build_registry(cfg)
        chain = o.chain_for({"tier": "easy", "forced": None}, reg, cfg)
        with self.assertRaises(o.AllFailed):
            o.call_chain(chain, "s", [{"role": "user", "content": "x"}], 5, 60)

    def test_easy_escalates_to_hard_when_easy_fails(self):
        cfg = make_cfg(
            {"bad": {"kind": "fake", "behavior": "fail"}, "strong": {"kind": "fake"}},
            {"easy": ["bad"], "hard": ["strong"], "review": ["strong"]},
        )
        reg = o.build_registry(cfg)
        r = o.execute_task(1, {"text": "salom", "tier": "easy", "forced": None}, reg, cfg, False)
        self.assertEqual((r["status"], r["provider"]), ("ok", "strong"))

    # ---- full stream ----
    def test_run_tasks_parallel_and_review(self):
        cfg = make_cfg({"d": {"kind": "fake"}}, {"easy": ["d"], "hard": ["d"], "review": ["d"]})
        reg = o.build_registry(cfg)
        lines = ["birinchi", "!ikkinchi qiyin", "d: uchinchi"]
        res = o.run_tasks(lines, reg, cfg, jobs=3, review=True)
        self.assertEqual([r["i"] for r in res], [1, 2, 3])
        self.assertTrue(all(r["status"] == "ok" for r in res))
        self.assertTrue(all(r["review"]["verdict"] == "OK" for r in res))

    def test_report_contains_sections(self):
        cfg = o.demo_config()
        reg = o.build_registry(cfg)
        res = o.run_tasks(["salom dunyo"], reg, cfg, 1, True)
        rep = o.build_report(res, {"when": "2026-12-20 22:00"})
        self.assertIn("# Orkestr Report", rep)
        self.assertIn("Reviewer instructions", rep)
        self.assertIn("Automatic review", rep)

    # ---- files and security ----
    def test_read_tasks_modes(self):
        p = Path(self.tmp.name) / "t.txt"
        p.write_text("# izoh\nbir\n\niki\n", encoding="utf-8")
        self.assertEqual(o.read_tasks(p), ["bir", "iki"])
        p.write_text("ko'p\nqatorli\n---\nikkinchi blok\n", encoding="utf-8")
        self.assertEqual(o.read_tasks(p), ["ko'p\nqatorli", "ikkinchi blok"])

    def test_keys_file_roundtrip_and_permissions(self):
        o.write_keys_file({"GEMINI_API_KEY": "abc12345xyz"})
        self.assertEqual(o.read_keys_file()["GEMINI_API_KEY"], "abc12345xyz")
        mode = oct(o.keys_path().stat().st_mode & 0o777)
        self.assertEqual(mode, "0o600")
        self.assertEqual(o.get_key("GEMINI_API_KEY"), "abc12345xyz")

    def test_redact_hides_keys(self):
        o._SECRETS.add("super-secret-key-999")
        self.assertNotIn("super-secret-key-999", o.redact("xato: super-secret-key-999 noto'g'ri"))
        o._SECRETS.add("short")
        self.assertNotIn("short", o.redact("xato: short"))

    def test_parse_verdict(self):
        self.assertEqual(o.parse_verdict("VERDICT: FIX\nxato"), "FIX")
        self.assertEqual(o.parse_verdict("verdict: ok"), "OK")
        self.assertEqual(o.parse_verdict("noma'lum"), "?")

    def test_main_demo_end_to_end(self):
        cwd = os.getcwd()
        os.chdir(self.tmp.name)
        try:
            Path("tasks.txt").write_text("birinchi\n!ikkinchi\n", encoding="utf-8")
            rc = o.main(["run", "tasks.txt", "--demo", "--review"])
            self.assertEqual(rc, 0)
            self.assertTrue(Path("report.md").exists())
            self.assertEqual(o.main(["runs"]), 0)
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
