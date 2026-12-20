#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
orkestr — multi-provider AI command-line orchestrator (Python 3.8+, no extra packages).

Idea: route simple tasks to affordable providers, complex tasks to stronger models, and
optionally have another AI review the results. Everything runs from the terminal.

Tezkor boshlash:
    orkestr init                  # sozlash fayllarini yaratadi
    orkestr keys set gemini       # securely enter a key
    orkestr providers             # show provider readiness
    orkestr ping                  # hammasini sinab ko'rish
    orkestr ask "Salom"           # ask one question
    orkestr chat                  # interactive chat
    orkestr run tasks.txt         # multiple tasks -> report.md
    orkestr run tasks.txt --demo  # offline demo without keys
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import copy
import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

VERSION = "0.2.1"

# --------------------------------------------------------------------------- #
# Sozlamalar
# --------------------------------------------------------------------------- #

DEFAULT_CONFIG = {
    "providers": {
        "gemini": {
            "kind": "gemini",
            "key_env": "GEMINI_API_KEY",
            "model": "gemini-3.1-flash-lite",
        },
        "groq": {
            "kind": "openai",
            "base_url": "https://api.groq.com/openai/v1",
            "key_env": "GROQ_API_KEY",
            "model": "openai/gpt-oss-120b",
        },
        "openrouter": {
            "kind": "openai",
            "base_url": "https://openrouter.ai/api/v1",
            "key_env": "OPENROUTER_API_KEY",
            "model": "google/gemma-4-31b-it:free",
        },
        "deepseek": {
            "kind": "openai",
            "base_url": "https://api.deepseek.com/v1",
            "key_env": "DEEPSEEK_API_KEY",
            "model": "deepseek-chat",
        },
        "openai": {
            "kind": "openai",
            "base_url": "https://api.openai.com/v1",
            "key_env": "OPENAI_API_KEY",
            "model": "gpt-4o-mini",
        },
        "anthropic": {
            "kind": "anthropic",
            "key_env": "ANTHROPIC_API_KEY",
            "model": "claude-sonnet-5-5",
        },
        "ollama": {
            "kind": "openai",
            "base_url": "http://localhost:11434/v1",
            "key_env": None,
            "model": "llama3.2",
        },
    },
    # Har daraja uchun provayderlar tartibi (kaliti borlari ishlatiladi).
    "tiers": {
        "easy": ["groq", "gemini", "openrouter", "deepseek", "ollama"],
        "hard": ["anthropic", "openai", "gemini", "deepseek", "openrouter"],
        "review": ["anthropic", "openai", "gemini", "deepseek"],
    },
    "jobs": 3,         # bir vaqtda nech tasks
    "timeout": 120,    # bitta requests uchun soniya
    "cooldown": 60,    # 429 (limit) dan keyin provayderga dam berish, soniya
    "retries": 2,      # vaqtinchalik xatoda (5xx, tarmoq) necha marta qayta urinish
    "retry_delay": 1.0,  # birinchi kutish (soniya); keyingilari 2x, 4x ...
    "daily_token_limit": 0,  # kuniga jami token chegarasi (0 = cheklanmagan)
    "max_file_kb": 200,      # @fayl / --file uchun eng katta hajm (KB)
    "smart_classify": False,  # qisqa vazifani arzon AI bilan oson/qiyinga ajratish
    "cache": False,          # same requestsga javobni diskda saqlash
    # Narxlar (USD / 1 million token): {"gemini": [input, output]}. Bo'sh = narx hisoblanmaydi.
    # Narxlarni provayder saytidan o'zingiz tekshirib yozing: ular tez o'zgaradi.
    "prices": {},
}

HARD_WORDS = (
    "tahlil", "analiz", "debug", "arxitektur", "optimiz", "xavfsizlik", "refaktor",
    "algoritm", "isbot", "strategiya", "architect", "security", "refactor", "prove",
    "migrat", "code review", "murakkab", "complex",
)

WORKER_SYSTEM = (
    "You are a task assistant. Complete the task accurately, clearly, and fully. "
    "State uncertainty clearly and do not invent information."
)
REVIEW_SYSTEM = (
    "You are a careful reviewer. You will receive a task and an AI-generated answer. "
    "Birinchi qatorga faqat 'VERDICT: OK' yoki 'VERDICT: FIX' yoz. "
    "Then briefly explain factual errors, invented claims, irrelevant content, "
    "and omissions. If FIX, provide a corrected version at the end."
)
CHAT_SYSTEM = "You are a helpful assistant. Reply in the language used by the user."


def home_dir() -> Path:
    return Path(os.environ.get("ORKESTR_HOME") or (Path.home() / ".orkestr"))


def config_path() -> Path:
    return home_dir() / "config.json"


def keys_path() -> Path:
    return home_dir() / "keys.env"


def runs_dir() -> Path:
    return home_dir() / "runs"


# --------------------------------------------------------------------------- #
# Chiroyli chiqish
# --------------------------------------------------------------------------- #

def _c(text: str, code: str) -> str:
    return "\033[%sm%s\033[0m" % (code, text) if sys.stdout.isatty() else text


def green(t): return _c(t, "32")
def red(t): return _c(t, "31")
def yellow(t): return _c(t, "33")
def dim(t): return _c(t, "2")
def bold(t): return _c(t, "1")


_print_lock = threading.Lock()


def say(*parts):
    with _print_lock:
        print(*parts, flush=True)


# --------------------------------------------------------------------------- #
# Kalitlar (muhit o'zgaruvchisi yoki ~/.orkestr/keys.env, chmod 600)
# --------------------------------------------------------------------------- #

_SECRETS = set()


def redact(text: str) -> str:
    for v in list(_SECRETS):
        if v:
            text = text.replace(v, "***")
    return text


def read_keys_file() -> dict:
    out = {}
    p = keys_path()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def write_keys_file(data: dict) -> None:
    home_dir().mkdir(parents=True, exist_ok=True)
    p = keys_path()
    lines = ["# orkestr credentials. Keep this file private; never commit it."]
    for k in sorted(data):
        lines.append("%s=%s" % (k, data[k]))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(str(p), stat.S_IRUSR | stat.S_IWUSR)  # faqat egasi o'qiy oladi (600)


KEYCHAIN_SERVICE = "orkestr"
_kc_cache = {}


def keychain_ok() -> bool:
    return sys.platform == "darwin" and shutil.which("security") is not None


def keychain_get(env_name):
    """macOS Keychain'dan o'qish (boshqa tizimlarda None). Natija xotirada saqlanadi."""
    if not keychain_ok():
        return None
    if env_name in _kc_cache:
        return _kc_cache[env_name]
    val = None
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE,
                            "-a", env_name, "-w"], capture_output=True, text=True, timeout=8)
        if r.returncode == 0:
            val = r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        val = None
    _kc_cache[env_name] = val
    return val


def keychain_set(env_name) -> bool:
    """Kalit buyruq satriga YOZILMAYDI: oxirgi `-w` bo'lsa macOS o'zi terminalda so'raydi."""
    try:
        r = subprocess.run(["security", "add-generic-password", "-s", KEYCHAIN_SERVICE,
                            "-a", env_name, "-U", "-w"])
    except (OSError, subprocess.SubprocessError):
        return False
    _kc_cache.pop(env_name, None)
    return r.returncode == 0


def keychain_remove(env_name) -> bool:
    try:
        r = subprocess.run(["security", "delete-generic-password", "-s", KEYCHAIN_SERVICE,
                            "-a", env_name], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.SubprocessError):
        return False
    _kc_cache.pop(env_name, None)
    return r.returncode == 0


def get_key(env_name):
    """Tartib: muhit o'zgaruvchisi, macOS Keychain, keys.env fayli."""
    if not env_name:
        return None
    v = os.environ.get(env_name) or keychain_get(env_name) or read_keys_file().get(env_name)
    if v:
        _SECRETS.add(v)
    return v or None


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

def load_config() -> dict:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    p = config_path()
    if p.exists():
        try:
            user = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            sys.exit("config.json o'qilmadi yoki buzilgan (%s): %s" % (p, redact(str(e))))
        if not isinstance(user, dict):
            sys.exit("config.json must contain a top-level JSON object")
        if not isinstance(user.get("providers", {}), dict) or not isinstance(user.get("tiers", {}), dict):
            sys.exit("providers and tiers in config.json must be JSON objects")
        for name, pc in user.get("providers", {}).items():
            if not isinstance(pc, dict):
                sys.exit("providers.%s must be a JSON object" % name)
            cfg["providers"].setdefault(name, {}).update(pc)
        cfg["tiers"].update(user.get("tiers", {}))
        for k in ("jobs", "timeout", "cooldown", "retries", "retry_delay", "daily_token_limit",
                  "max_file_kb", "smart_classify", "cache"):
            if k in user:
                cfg[k] = user[k]
        cfg["prices"].update(user.get("prices", {}))
    return cfg


def demo_config() -> dict:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["providers"] = {"demo": {"kind": "fake", "behavior": "echo", "model": "demo-1"}}
    cfg["tiers"] = {"easy": ["demo"], "hard": ["demo"], "review": ["demo"]}
    return cfg


# --------------------------------------------------------------------------- #
# Provayderlar
# --------------------------------------------------------------------------- #

class ProviderError(Exception):
    def __init__(self, msg, status=None, transient=False):
        super().__init__(msg)
        self.status = status
        self.transient = transient  # qayta urinsa bo'ladigan xato (tarmoq uzilishi)


class ContextError(Exception):
    pass


class AllFailed(Exception):
    def __init__(self, attempts):
        super().__init__("All providers failed")
        self.attempts = attempts


class Reply:
    def __init__(self, text, tin=0, tout=0):
        self.text = text
        self.tin = tin
        self.tout = tout


def _map_exc(e, timeout):
    if isinstance(e, urllib.error.HTTPError):
        detail = e.read().decode("utf-8", "ignore")[:300]
        return ProviderError("HTTP %s: %s" % (e.code, redact(detail)), status=e.code)
    if isinstance(e, urllib.error.URLError):
        return ProviderError("Network error: %s" % redact(str(e.reason)), transient=True)
    if isinstance(e, (socket.timeout, TimeoutError)):
        return ProviderError("Request timed out after %s seconds" % timeout)
    return ProviderError("Network error: %s" % redact(str(e)), transient=True)


def explain_error(e) -> str:
    """Xato kodiga qarab nima qilish kerakligini aytadi (ping natijasini tahlil qilishga yordam)."""
    st = getattr(e, "status", None)
    if st in (401, 403):
        return "Invalid key or insufficient permission. Re-enter it with `orkestr keys set NAME`."
    if st == 404:
        return "Model or URL not found. Run `orkestr models NAME` to list available models."
    if st == 400:
        return "Request rejected. Check the model name and request parameters."
    if st == 429:
        return "Rate limit or insufficient account balance. Check your provider dashboard."
    if st and st >= 500:
        return "Provider server error. Try again later."
    return ""


def http_post_json(url, headers, body, timeout):
    data = json.dumps(body).encode("utf-8")
    hdrs = {"Content-Type": "application/json", "User-Agent": "orkestr/" + VERSION}
    hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except OSError as e:
        raise _map_exc(e, timeout)
    except json.JSONDecodeError:
        raise ProviderError("Response is not valid JSON")


def http_get_json(url, headers, timeout):
    hdrs = {"User-Agent": "orkestr/" + VERSION}
    hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except OSError as e:
        raise _map_exc(e, timeout)
    except json.JSONDecodeError:
        raise ProviderError("Response is not valid JSON")


def http_post_sse(url, headers, body, timeout):
    """Server-Sent Events: har `data:` qatorini JSON sifatida beradi (generator)."""
    data = json.dumps(body).encode("utf-8")
    hdrs = {"Content-Type": "application/json", "User-Agent": "orkestr/" + VERSION,
            "Accept": "text/event-stream"}
    hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            for raw in r:
                line = raw.decode("utf-8", "ignore").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    return
                try:
                    yield json.loads(payload)
                except json.JSONDecodeError:
                    continue
    except OSError as e:
        raise _map_exc(e, timeout)


class Provider:
    def __init__(self, name, cfg):
        self.name = name
        self.cfg = cfg
        self.kind = cfg.get("kind", "openai")
        override = os.environ.get("ORKESTR_MODEL_" + re.sub(r"\W", "_", name.upper()))
        self.model = override or cfg.get("model", "")
        self.calls = 0  # faqat sinov uchun (fake)

    def key(self):
        return get_key(self.cfg.get("key_env"))

    def needs_key(self):
        return bool(self.cfg.get("key_env"))

    def available(self):
        if self.needs_key():
            return bool(self.key())
        return self.reachable()

    def reachable(self):
        """Kalitsiz (lokal) provayder uchun: server haqiqatan ishlayaptimi?"""
        if self.kind == "fake":
            return True
        base = self.cfg.get("base_url", "")
        m = re.match(r"^https?://([^/:]+)(?::(\d+))?", base)
        if not m:
            return True
        port = int(m.group(2) or (443 if base.startswith("https") else 80))
        try:
            socket.create_connection((m.group(1), port), timeout=0.4).close()
            return True
        except OSError:
            return False

    def complete(self, system, messages, timeout=120):
        if self.kind == "openai":
            return self._openai(system, messages, timeout)
        if self.kind == "gemini":
            return self._gemini(system, messages, timeout)
        if self.kind == "anthropic":
            return self._anthropic(system, messages, timeout)
        if self.kind == "fake":
            return self._fake(system, messages)
        raise ProviderError("Unknown provider kind: %s" % self.kind)

    # -- OpenAI-mos (OpenAI, Groq, OpenRouter, DeepSeek, Ollama, LM Studio ...) --
    def _openai(self, system, messages, timeout):
        base = self.cfg.get("base_url", "https://api.openai.com/v1").rstrip("/")
        msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
        headers = {}
        key = self.key()
        if key:
            headers["Authorization"] = "Bearer " + key
        res = http_post_json(base + "/chat/completions", headers,
                             {"model": self.model, "messages": msgs}, timeout)
        try:
            text = res["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise ProviderError("Unexpected response: %s" % redact(json.dumps(res)[:200]))
        u = res.get("usage") or {}
        return Reply(text.strip(), u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

    # -- Google Gemini --
    def _gemini(self, system, messages, timeout):
        key = self.key()
        base = self.cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        url = "%s/models/%s:generateContent" % (base, self.model)
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user",
             "parts": [{"text": m["content"]}]}
            for m in messages
        ]
        body = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        res = http_post_json(url, {"x-goog-api-key": key or ""}, body, timeout)
        cands = res.get("candidates") or []
        if not cands:
            fb = res.get("promptFeedback")
            raise ProviderError("Gemini returned no usable response (it may have been blocked): %s" % redact(str(fb)[:150]))
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if not text:
            raise ProviderError("Gemini returned an empty response")
        u = res.get("usageMetadata") or {}
        return Reply(text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0))

    # -- Anthropic (Claude) --
    def _anthropic(self, system, messages, timeout):
        headers = {"x-api-key": self.key() or "", "anthropic-version": "2023-06-01"}
        body = {"model": self.model, "max_tokens": int(self.cfg.get("max_tokens", 4096)),
                "messages": list(messages)}
        if system:
            body["system"] = system
        base = self.cfg.get("base_url", "https://api.anthropic.com/v1").rstrip("/")
        res = http_post_json(base + "/messages", headers, body, timeout)
        text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text").strip()
        if not text:
            raise ProviderError("Anthropic returned an empty response")
        u = res.get("usage") or {}
        return Reply(text, u.get("input_tokens", 0), u.get("output_tokens", 0))

    # -- Sinov uchun soxta provayder (kalitsiz) --
    def _fake(self, system, messages):
        self.calls += 1
        behavior = self.cfg.get("behavior", "echo")
        if behavior == "fail":
            raise ProviderError("simulated error", status=500)
        if behavior == "ratelimit":
            raise ProviderError("simulated rate limit", status=429)
        if behavior == "flaky" and self.calls <= int(self.cfg.get("fail_times", 1)):
            raise ProviderError("simulated temporary error", status=503)
        if behavior == "fixed":
            return Reply(self.cfg.get("reply", "OK"), 5, 3)
        last = messages[-1]["content"] if messages else ""
        if "VERDICT" in (system or ""):
            return Reply("VERDICT: OK\nDemo review: no issues found.", 10, 8)
        return Reply("[%s] %s" % (self.name, last[:160].replace("\n", " ")), len(last) // 4, 12)

    # -- Oqim (streaming): matn bo'laklarini beradi, `out` ga yig'adi --
    def stream(self, system, messages, timeout, out):
        if self.kind == "openai":
            return self._openai_stream(system, messages, timeout, out)
        if self.kind == "gemini":
            return self._gemini_stream(system, messages, timeout, out)
        if self.kind == "anthropic":
            return self._anthropic_stream(system, messages, timeout, out)
        if self.kind == "fake":
            return self._fake_stream(system, messages, out)
        raise ProviderError("Unknown provider kind: %s" % self.kind)

    def _finish_stream(self, out):
        if not out.text.strip():
            raise ProviderError("%s: stream returned no response" % self.name)

    def _openai_stream(self, system, messages, timeout, out):
        base = self.cfg.get("base_url", "https://api.openai.com/v1").rstrip("/")
        msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
        headers = {}
        key = self.key()
        if key:
            headers["Authorization"] = "Bearer " + key
        body = {"model": self.model, "messages": msgs, "stream": True,
                "stream_options": {"include_usage": True}}
        for obj in http_post_sse(base + "/chat/completions", headers, body, timeout):
            if isinstance(obj, dict) and obj.get("error"):
                raise ProviderError(redact(json.dumps(obj["error"])[:200]))
            for ch in (obj.get("choices") or []):
                piece = (ch.get("delta") or {}).get("content")
                if piece:
                    out.text += piece
                    yield piece
            u = obj.get("usage")
            if u:
                out.tin = u.get("prompt_tokens", out.tin)
                out.tout = u.get("completion_tokens", out.tout)
        self._finish_stream(out)

    def _gemini_stream(self, system, messages, timeout, out):
        base = self.cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        url = "%s/models/%s:streamGenerateContent?alt=sse" % (base, self.model)
        contents = [{"role": "model" if m["role"] == "assistant" else "user",
                     "parts": [{"text": m["content"]}]} for m in messages]
        body = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        for obj in http_post_sse(url, {"x-goog-api-key": self.key() or ""}, body, timeout):
            cands = obj.get("candidates") or []
            if cands:
                for part in ((cands[0].get("content") or {}).get("parts") or []):
                    piece = part.get("text", "")
                    if piece and not part.get("thought"):
                        out.text += piece
                        yield piece
            u = obj.get("usageMetadata")
            if u:
                out.tin = u.get("promptTokenCount", out.tin)
                out.tout = u.get("candidatesTokenCount", out.tout)
        self._finish_stream(out)

    def _anthropic_stream(self, system, messages, timeout, out):
        headers = {"x-api-key": self.key() or "", "anthropic-version": "2023-06-01"}
        body = {"model": self.model, "max_tokens": int(self.cfg.get("max_tokens", 4096)),
                "messages": list(messages), "stream": True}
        if system:
            body["system"] = system
        base = self.cfg.get("base_url", "https://api.anthropic.com/v1").rstrip("/")
        for obj in http_post_sse(base + "/messages", headers, body, timeout):
            t = obj.get("type")
            if t == "error":
                raise ProviderError(redact(json.dumps(obj.get("error"))[:200]))
            if t == "message_start":
                out.tin = ((obj.get("message") or {}).get("usage") or {}).get("input_tokens", out.tin)
            elif t == "content_block_delta":
                d = obj.get("delta") or {}
                if d.get("type") == "text_delta" and d.get("text"):
                    out.text += d["text"]
                    yield d["text"]
            elif t == "message_delta":
                out.tout = (obj.get("usage") or {}).get("output_tokens", out.tout)
        self._finish_stream(out)

    def _fake_stream(self, system, messages, out):
        r = self._fake(system, messages)  # xato bo'lsa shu yerda ko'tariladi
        out.tin, out.tout = r.tin, r.tout
        third = max(1, len(r.text) // 3)
        for i in range(0, len(r.text), third):
            piece = r.text[i:i + third]
            out.text += piece
            yield piece

    # -- Mavjud modellar ro'yxati (model nomi eskirganda) --
    def list_models(self, timeout=30):
        if self.kind == "openai":
            base = self.cfg.get("base_url", "https://api.openai.com/v1").rstrip("/")
            headers = {"Authorization": "Bearer " + self.key()} if self.key() else {}
            res = http_get_json(base + "/models", headers, timeout)
            return sorted(m.get("id", "") for m in res.get("data", []) if m.get("id"))
        if self.kind == "gemini":
            base = self.cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            res = http_get_json(base + "/models?pageSize=200", {"x-goog-api-key": self.key() or ""}, timeout)
            names = []
            for m in res.get("models", []):
                if "generateContent" in (m.get("supportedGenerationMethods") or []):
                    names.append(m.get("name", "").replace("models/", "", 1))
            return sorted(n for n in names if n)
        if self.kind == "anthropic":
            base = self.cfg.get("base_url", "https://api.anthropic.com/v1").rstrip("/")
            headers = {"x-api-key": self.key() or "", "anthropic-version": "2023-06-01"}
            res = http_get_json(base + "/models?limit=100", headers, timeout)
            return sorted(m.get("id", "") for m in res.get("data", []) if m.get("id"))
        raise ProviderError("Model listing is not supported for this provider kind")


def build_registry(cfg) -> dict:
    return {n: Provider(n, pc) for n, pc in cfg["providers"].items()}


# --------------------------------------------------------------------------- #
# Yo'naltirish (router), zaxira (fallback), limitdan dam olish (cooldown)
# --------------------------------------------------------------------------- #

_cool = {}
_cool_lock = threading.Lock()


def set_cooling(name, secs):
    with _cool_lock:
        _cool[name] = time.time() + secs


def cooling(name) -> bool:
    with _cool_lock:
        return _cool.get(name, 0) > time.time()


def reset_cooldowns():
    with _cool_lock:
        _cool.clear()


# --------------------------------------------------------------------------- #
# Token hisobi, byudjet, narx
# --------------------------------------------------------------------------- #

_budget_lock = threading.Lock()
_budget = {"limit": 0, "used": 0}
_usage_lock = threading.Lock()


def set_run_budget(limit):
    with _budget_lock:
        _budget["limit"] = int(limit or 0)
        _budget["used"] = 0


def usage_path() -> Path:
    return home_dir() / "usage.json"


def load_usage() -> dict:
    p = usage_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def record_usage(name, tin, tout):
    with _usage_lock:
        data = load_usage()
        day = datetime.now().strftime("%Y-%m-%d")
        e = data.setdefault(day, {}).setdefault(name, {"calls": 0, "tin": 0, "tout": 0})
        e["calls"] += 1
        e["tin"] += int(tin or 0)
        e["tout"] += int(tout or 0)
        home_dir().mkdir(parents=True, exist_ok=True)
        tmp = usage_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(str(tmp), str(usage_path()))


def today_tokens() -> int:
    day = load_usage().get(datetime.now().strftime("%Y-%m-%d"), {})
    return sum(v.get("tin", 0) + v.get("tout", 0) for v in day.values())


def price_cost(prices, name, tin, tout):
    """USD yoki None (narx kiritilmagan bo'lsa)."""
    pr = (prices or {}).get(name)
    if not pr or len(pr) != 2:
        return None
    return (tin * float(pr[0]) + tout * float(pr[1])) / 1e6


def over_budget(cfg):
    """Chegaradan oshgan bo'lsa sababini (matn), aks holda None qaytaradi."""
    with _budget_lock:
        lim, used = _budget["limit"], _budget["used"]
    if lim and used >= lim:
        return "Run token budget exhausted (%d/%d tokens)" % (used, lim)
    dl = int(cfg.get("daily_token_limit") or 0)
    if dl and today_tokens() >= dl:
        return "Daily token limit reached (%d)" % dl
    return None


# --------------------------------------------------------------------------- #
# Fayl konteksti: --file va vazifadagi @fayl
# --------------------------------------------------------------------------- #

SENSITIVE_NAMES = {".env", "keys.env", "id_rsa", "id_ed25519", "id_ecdsa", "credentials",
                   ".npmrc", ".pypirc", ".netrc", ".git-credentials"}
SENSITIVE_SUFFIX = (".pem", ".key", ".p12", ".pfx", ".keystore")
_REF_RE = re.compile(r"(?<!\S)@([^\s@]+)")


def is_sensitive(path: Path) -> bool:
    n = path.name.lower()
    if n in SENSITIVE_NAMES or n.startswith(".env.") or n.endswith(SENSITIVE_SUFFIX):
        return True
    return home_dir().resolve() in path.resolve().parents


def read_context_file(path: Path, max_kb=200) -> str:
    if is_sensitive(path):
        raise ContextError("%s may be sensitive and will not be sent" % path.name)
    size = path.stat().st_size
    if size > max_kb * 1024:
        raise ContextError("%s is too large (%d KB; limit %d KB, set max_file_kb in config)"
                           % (path.name, size // 1024, max_kb))
    raw = path.read_bytes()
    if b"\x00" in raw[:4096]:
        raise ContextError("%s is not a text file" % path.name)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ContextError("%s is not valid UTF-8 text" % path.name)


def file_block(path: Path, max_kb=200) -> str:
    body = read_context_file(path, max_kb)
    return "=== FILE: %s ===\n%s\n=== END FILE ===" % (path.name, body.rstrip("\n"))


def expand_file_refs(text, max_kb=200, base=None):
    """Matndagi @yo'l'larni fayl mazmuni bilan to'ldiradi. Fayl topilmasa, matn o'zgarmaydi
    (masalan, @username). Qaytaradi: (yangi_matn, [fayl nomlari])."""
    found = []

    def repl(m):
        token = m.group(1)
        core = token.rstrip(".,;:!?)\"'")
        tail = token[len(core):]
        pth = Path(core).expanduser()
        if base and not pth.is_absolute():
            pth = Path(base) / pth
        if not core or not pth.is_file():
            return m.group(0)
        found.append(pth)
        return pth.name + tail

    new_text = _REF_RE.sub(repl, text)
    if not found:
        return text, []
    blocks = []
    seen = set()
    for pth in found:
        if pth in seen:
            continue
        seen.add(pth)
        blocks.append(file_block(pth, max_kb))
    return new_text + "\n\n" + "\n\n".join(blocks), [pth.name for pth in dict.fromkeys(found)]


def attach_files(text, paths, max_kb=200):
    """`--file` bilan berilgan fayllarni matn oxiriga qo'shadi. Qaytaradi: (matn, [(nom, KB)])."""
    blocks, info = [], []
    for raw in paths:
        pth = Path(raw).expanduser()
        if not pth.is_file():
            raise ContextError("File not found: %s" % raw)
        blocks.append(file_block(pth, max_kb))
        info.append((pth.name, max(1, pth.stat().st_size // 1024)))
    return text + "\n\n" + "\n\n".join(blocks), info


# --------------------------------------------------------------------------- #
# Natija keshi (same requestsga qayta pul sarflamaslik)
# --------------------------------------------------------------------------- #

def cache_dir() -> Path:
    return home_dir() / "cache"


def cache_key(system, messages, extra="") -> str:
    blob = json.dumps([system, messages, extra], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def cache_get(key):
    f = cache_dir() / (key + ".json")
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def cache_put(key, text, provider, model):
    d = cache_dir()
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(str(d), stat.S_IRWXU)
    except OSError:
        pass
    f = d / (key + ".json")
    f.write_text(json.dumps({"text": text, "provider": provider, "model": model},
                            ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(str(f), stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def cache_clear() -> int:
    d = cache_dir()
    n = 0
    if d.exists():
        for f in d.glob("*.json"):
            f.unlink()
            n += 1
    return n


# --------------------------------------------------------------------------- #
# Aqlli tasnif va reja
# --------------------------------------------------------------------------- #

SMART_SYSTEM = (
    "Vazifa murakkabligini bahola. Faqat bitta so'z yoz: EASY yoki HARD. "
    "HARD: ko'p bosqichli fikrlash, kod tahlili, arxitektura, xavfsizlik, uzun yozuv. "
    "EASY: qisqa fakt, oddiy tushuntirish, tarjima, kichik o'zgartirish."
)

PLAN_SYSTEM = (
    "Sen loyiha rejalovchisisan. Foydalanuvchi maqsadini {n} tadan oshmaydigan, bir-biridan "
    "mustaqil, aniq vazifalarga bo'l. Har vazifa BITTA qatorda va o'z-o'zidan tushunarli bo'lsin "
    "(boshqa vazifaga havola qilma). Murakkab vazifa (tahlil, arxitektura, xatoni topish) boshiga "
    "'!' qo'y, oddiy vazifa boshiga '~' qo'y. Raqam, ro'yxat belgisi, sarlavha va izoh yozma: "
    "faqat vazifa qatorlari."
)


def smart_classify(text, registry, cfg):
    """Arzon modeldan so'rab 'easy'/'hard' oladi. Muvaffaqiyatsiz bo'lsa None."""
    names = [n for n in cfg["tiers"].get("easy", []) if n in registry and registry[n].available()]
    if not names:
        return None
    try:
        reply, _, _, _ = call_chain([registry[n] for n in names], SMART_SYSTEM,
                                    [{"role": "user", "content": text[:1500]}],
                                    min(cfg["timeout"], 30), cfg["cooldown"], 0, 0)
    except AllFailed:
        return None
    m = re.search(r"\b(EASY|HARD)\b", reply.text.upper())
    return m.group(1).lower() if m else None


def parse_plan(text, n=8):
    """Model javobidan vazifa qatorlarini ajratadi (raqam/belgi/kod-qatorlarini tozalab)."""
    out = []
    for line in text.splitlines():
        t = line.strip()
        if not t or t.startswith("```") or t.startswith("#") or re.fullmatch(r"-{3,}", t):
            continue
        t = re.sub(r"^(?:[-*\u2022]|\d+[.)])\s+", "", t).strip()
        if t:
            out.append(t)
    return out[: max(1, n)]


def classify(text: str) -> str:
    t = text.lower()
    if len(text) > 280 or text.count("\n") >= 3:
        return "hard"
    return "hard" if any(w in t for w in HARD_WORDS) else "easy"


def parse_task(line: str, registry: dict) -> dict:
    """Sintaksis: '!' = qiyin, '~' = oson, 'gemini: ...' = force this provider."""
    text = line.strip()
    tier = None
    forced = None
    if text.startswith("!"):
        tier, text = "hard", text[1:].lstrip()
    elif text.startswith("~"):
        tier, text = "easy", text[1:].lstrip()
    m = re.match(r"^([A-Za-z0-9_-]+):\s+(.*)$", text, re.S)
    if m and m.group(1).lower() in registry:
        forced, text = m.group(1).lower(), m.group(2)
    return {"text": text, "tier": tier or classify(text), "forced": forced,
            "explicit": bool(tier or forced)}


def chain_for(task: dict, registry: dict, cfg: dict) -> list:
    if task.get("forced"):
        p = registry.get(task["forced"])
        return [p] if p else []
    primary = cfg["tiers"].get(task["tier"], [])
    other = "hard" if task["tier"] == "easy" else "easy"
    order = list(primary) + [n for n in cfg["tiers"].get(other, []) if n not in primary]
    return [registry[n] for n in order if n in registry and registry[n].available()]


def _account(p, reply):
    """Token hisobi: run byudjeti va kunlik daftar (fake provayder daftarga yozilmaydi)."""
    with _budget_lock:
        _budget["used"] += reply.tin + reply.tout
    if p.kind != "fake":
        record_usage(p.name, reply.tin, reply.tout)


def call_chain(chain, system, messages, timeout, cooldown=60, retries=0, retry_delay=0.0):
    attempts = []
    for p in chain:
        if cooling(p.name):
            attempts.append((p.name, "limitdan dam olmoqda"))
            continue
        last = None
        for attempt in range(retries + 1):
            t0 = time.time()
            try:
                reply = p.complete(system, messages, timeout)
                _account(p, reply)
                return reply, p, attempts, time.time() - t0
            except ProviderError as e:
                last = e
                if e.status == 429:
                    set_cooling(p.name, cooldown)
                    break
                retryable = (e.status in (500, 502, 503, 504)) or e.transient
                if retryable and attempt < retries:
                    time.sleep(retry_delay * (2 ** attempt))
                    continue
                break
        attempts.append((p.name, str(last)[:160]))
    raise AllFailed(attempts)


def stream_chain(chain, system, messages, timeout, cooldown, retries, retry_delay, on_text):
    """call_chain'ning oqimli varianti. Matn chiqa boshlagach, boshqa provayderga o'tilmaydi."""
    attempts = []
    for p in chain:
        if cooling(p.name):
            attempts.append((p.name, "limitdan dam olmoqda"))
            continue
        last = None
        for attempt in range(retries + 1):
            out = Reply("")
            started = False
            t0 = time.time()
            try:
                for piece in p.stream(system, messages, timeout, out):
                    started = True
                    on_text(piece)
                out.text = out.text.strip()
                _account(p, out)
                return out, p, attempts, time.time() - t0
            except ProviderError as e:
                last = e
                if started:
                    attempts.append((p.name, "oqim o'rtada uzildi: %s" % str(e)[:120]))
                    raise AllFailed(attempts)
                if e.status == 429:
                    set_cooling(p.name, cooldown)
                    break
                retryable = (e.status in (500, 502, 503, 504)) or e.transient
                if retryable and attempt < retries:
                    time.sleep(retry_delay * (2 ** attempt))
                    continue
                break
        attempts.append((p.name, str(last)[:160]))
    raise AllFailed(attempts)


def parse_verdict(text: str) -> str:
    m = re.search(r"VERDICT:\s*(OK|FIX)", text[:300], re.I)
    return m.group(1).upper() if m else "?"


# --------------------------------------------------------------------------- #
# Vazifalarni bajarish
# --------------------------------------------------------------------------- #

def read_tasks(path) -> list:
    raw = Path(path).read_text(encoding="utf-8")
    if re.search(r"^---\s*$", raw, re.M):  # ko'p qatorli bloklar
        return [b.strip() for b in re.split(r"^---\s*$", raw, flags=re.M) if b.strip()]
    return [l.strip() for l in raw.splitlines() if l.strip() and not l.strip().startswith("#")]


def execute_task(idx, task, registry, cfg, review) -> dict:
    res = {"i": idx, "task": task["text"], "tier": task["tier"], "forced": task["forced"],
           "status": "error", "provider": None, "model": None, "answer": "", "attempts": [],
           "tin": 0, "tout": 0, "secs": 0.0, "review": None, "files": [], "cached": False}
    why = over_budget(cfg)
    if why:
        res.update(status="skipped", answer="Skipped: " + why)
        return res
    if (cfg.get("smart_classify") and not task.get("explicit") and not task["forced"]
            and task["tier"] == "easy"):
        t = smart_classify(task["text"], registry, cfg)
        if t:
            task = dict(task, tier=t)
            res["tier"] = t
    chain = chain_for(task, registry, cfg)
    if not chain:
        res["answer"] = "No provider is ready for this task. Add a key with `orkestr keys set NAME`."
        return res
    try:
        send, files = expand_file_refs(task["text"], cfg.get("max_file_kb", 200))
    except ContextError as e:
        res["answer"] = "Fayl xatosi: %s" % e
        return res
    res["files"] = files
    messages = [{"role": "user", "content": send}]
    key = cache_key(WORKER_SYSTEM, messages, "%s|%s" % (task["tier"], task["forced"])) if cfg.get("cache") else None
    hit = cache_get(key) if key else None
    if hit:
        res.update(status="ok", provider=hit["provider"], model=hit["model"], answer=hit["text"], cached=True)
    else:
        try:
            reply, p, attempts, secs = call_chain(
                chain, WORKER_SYSTEM, messages, cfg["timeout"], cfg["cooldown"],
                cfg.get("retries", 0), cfg.get("retry_delay", 0))
        except AllFailed as e:
            res["attempts"] = e.attempts
            res["answer"] = "All providers failed: " + "; ".join("%s: %s" % a for a in e.attempts)
            return res
        res.update(status="ok", provider=p.name, model=p.model, answer=reply.text,
                   attempts=attempts, tin=reply.tin, tout=reply.tout, secs=round(secs, 2))
        if key:
            cache_put(key, reply.text, p.name, p.model)
    if review and not over_budget(cfg):
        res["review"] = review_answer(send, res["answer"], res["provider"], registry, cfg)
    return res


def review_answer(task_text, answer, worker_name, registry, cfg):
    names = [n for n in cfg["tiers"].get("review", []) if n in registry and registry[n].available()]
    # Ishchining o'zi bo'lmagan modelni oldinga qo'yamiz (mustaqil nazar)
    names.sort(key=lambda n: n == worker_name)
    chain = [registry[n] for n in names]
    if not chain:
        return None
    prompt = "VAZIFA:\n%s\n\nISHCHI JAVOBI:\n%s" % (task_text, answer)
    try:
        reply, p, _, _ = call_chain(chain, REVIEW_SYSTEM, [{"role": "user", "content": prompt}],
                                    cfg["timeout"], cfg["cooldown"],
                                    cfg.get("retries", 0), cfg.get("retry_delay", 0))
    except AllFailed:
        return None
    return {"provider": p.name, "model": p.model, "verdict": parse_verdict(reply.text),
            "text": reply.text, "tin": reply.tin, "tout": reply.tout}


def run_tasks(lines, registry, cfg, jobs, review) -> list:
    tasks = [parse_task(l, registry) for l in lines]
    total = len(tasks)
    results = [None] * total

    def work(i):
        r = execute_task(i + 1, tasks[i], registry, cfg, review)
        mark = green("✓") if r["status"] == "ok" else (yellow("–") if r["status"] == "skipped" else red("✗"))
        who = "%s" % (r["provider"] or "-")
        if r.get("cached"):
            who += "*"
        verdict = ""
        if r["review"]:
            verdict = " | tekshiruv: " + r["review"]["verdict"]
        say("[%d/%d] %s %-10s %5.1fs  %s%s" % (i + 1, total, mark, who, r["secs"],
                                               task_preview(tasks[i]["text"]), verdict))
        return i, r

    with cf.ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        for i, r in ex.map(work, range(total)):
            results[i] = r
    return results


def task_preview(text, n=60):
    one = " ".join(text.split())
    return one if len(one) <= n else one[: n - 1] + "…"


# --------------------------------------------------------------------------- #
# Hisobot
# --------------------------------------------------------------------------- #

def build_report(results, meta) -> str:
    ok = sum(1 for r in results if r["status"] == "ok")
    lines = [
        "# Orkestr Report",
        "Date: %s | Tasks: %d | Succeeded: %d | Failed: %d"
        % (meta["when"], len(results), ok, len(results) - ok),
        "",
        "## Reviewer instructions",
        "Below are tasks completed by worker AIs. Check each result for factual errors, "
        "fabricated claims, irrelevant content, and omissions. "
        "Then provide a corrected final version. Be concise and specific.",
        "",
    ]
    for r in results:
        label = {"ok": "OK", "skipped": "O'TKAZILDI"}.get(r["status"], "XATO")
        lines += [
            "## Task %d [%s]" % (r["i"], label),
            "**Prompt:** %s" % r["task"],
            "**Tier:** %s | **Worker:** %s (%s) | %ss | tokens: %d → %d%s"
            % (r["tier"], r["provider"] or "-", r["model"] or "-", r["secs"], r["tin"], r["tout"],
               " | from cache" if r.get("cached") else ""),
            ("**Files:** " + ", ".join(r["files"])) if r.get("files") else "",
            "",
            "**Result:**",
            r["answer"],
            "",
        ]
        if r["attempts"] and r["status"] == "ok":
            lines.append("_Zaxira ishladi: " + "; ".join("%s → %s" % a for a in r["attempts"]) + "_")
            lines.append("")
        if r["review"]:
            rv = r["review"]
            lines += ["**Automatic review (%s, %s): %s**" % (rv["provider"], rv["model"], rv["verdict"]),
                      rv["text"], ""]
        lines += ["---", ""]
    return "\n".join(lines)


def save_run(results, meta) -> Path:
    d = runs_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / (datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
    p.write_text(json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    return p


# --------------------------------------------------------------------------- #
# Buyruqlar
# --------------------------------------------------------------------------- #

TASKS_TEMPLATE = """\
# One task per line. Separate multiline task blocks with --- .
# Prefixes: ! hard (stronger model), ~ easy (lower-cost model)
#            gemini: ...  force a provider
Explain three ways to sort a list in Python, with examples
~How do I copy a file from the terminal on a Mac?
!Analyze the security risks of a terminal tool that combines multiple AI providers.
"""


def cmd_init(args, cfg, reg):
    home_dir().mkdir(parents=True, exist_ok=True)
    runs_dir().mkdir(parents=True, exist_ok=True)
    if not config_path().exists():
        config_path().write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        say(green("✓") + " config yaratildi: %s" % config_path())
    else:
        say("• config bor: %s" % config_path())
    if not keys_path().exists():
        write_keys_file({})
        say(green("✓") + " created private key file: %s" % keys_path())
    t = Path("tasks.txt")
    if not t.exists():
        t.write_text(TASKS_TEMPLATE, encoding="utf-8")
        say(green("✓") + " sample tasks: ./tasks.txt")
    say("")
    say(bold("Next steps:"))
    say("  1) orkestr keys set gemini     (enter key at hidden prompt)")
    say("  2) orkestr providers           (check readiness)")
    say("  3) orkestr run tasks.txt --demo   (offline demo)   or   orkestr run tasks.txt")
    return 0


def _resolve_key_name(name, cfg):
    pc = cfg["providers"].get(name)
    if pc and pc.get("key_env"):
        return pc["key_env"]
    return name


def cmd_keys(args, cfg, reg):
    data = read_keys_file()
    if args.action == "list":
        say(bold("API keys") + dim("  (values are never shown)"))
        for n, pc in cfg["providers"].items():
            env = pc.get("key_env")
            if not env:
                say("  %-11s no key required" % n)
                continue
            if os.environ.get(env):
                where = "muhit"
            elif keychain_get(env):
                where = "Keychain"
            elif env in data:
                where = "fayl"
            else:
                where = None
            say("  %-11s %s  %s" % (n, green("configured (%s)" % where) if where else yellow("missing"), dim(env)))
        return 0
    if not args.name:
        say(red("Nomni kiriting, masalan: orkestr keys %s gemini" % args.action))
        return 2
    env = _resolve_key_name(args.name, cfg)
    if args.action == "set":
        if args.keychain:
            if not keychain_ok():
                say(red("Keychain is available only on macOS. Retry without `--keychain` to use keys.env."))
                return 2
            say(dim("macOS will prompt for the key twice; input stays hidden."))
            if keychain_set(env):
                say(green("✓") + " Saved to Keychain: %s" % env)
                if env in data:
                    say(yellow("• an older copy remains in keys.env. Remove it with: orkestr keys remove %s" % args.name))
                return 0
            say(red("Could not save to Keychain."))
            return 1
        val = getpass.getpass("%s kalitini kiriting (ko'rinmaydi): " % env).strip()
        if not val:
            say(red("Empty input; nothing changed."))
            return 1
        data[env] = val
        write_keys_file(data)
        say(green("✓") + " Saved: %s" % env)
    elif args.action == "remove":
        removed = False
        if env in data:
            del data[env]
            write_keys_file(data)
            removed = True
            say(green("✓") + " Removed from keys.env: %s" % env)
        if keychain_ok() and keychain_get(env) and keychain_remove(env):
            removed = True
            say(green("✓") + " Removed from Keychain: %s" % env)
        if not removed:
            say("No saved key found: %s" % env)
    return 0


def cmd_providers(args, cfg, reg):
    say(bold("Provayderlar"))
    for n, p in reg.items():
        ok = p.available()
        if ok:
            status = green("ready")
        else:
            status = yellow("missing key") if p.needs_key() else yellow("offline")
        say("  %-11s %-8s %-30s %s" % (n, status, p.model, dim(p.cfg.get("key_env") or "no key required")))
    say("")
    for tier in ("easy", "hard", "review"):
        ready = [n for n in cfg["tiers"].get(tier, []) if n in reg and reg[n].available()]
        say("  %-7s %s" % (tier, " → ".join(ready) if ready else red("none ready")))
    return 0


def cmd_ping(args, cfg, reg):
    names = [args.name] if args.name else [n for n, p in reg.items() if p.available()]
    if not names:
        say(yellow("No provider is ready. First run: orkestr keys set gemini"))
        return 1
    bad = 0
    for n in names:
        p = reg.get(n)
        if not p:
            say(red("Noma'lum provider: %s" % n))
            bad += 1
            continue
        t0 = time.time()
        try:
            r = p.complete("Qisqa javob ber.", [{"role": "user", "content": "Faqat 'OK' deb yoz."}], cfg["timeout"])
            say("%s %-11s %-28s %.1fs  %s" % (green("✓"), n, p.model, time.time() - t0, dim(r.text[:40].replace("\n", " "))))
        except ProviderError as e:
            bad += 1
            say("%s %-11s %-28s %s" % (red("✗"), n, p.model, str(e)[:140]))
            hint = explain_error(e)
            if hint:
                say("    " + yellow("→ " + hint))
    return 1 if bad else 0


def cmd_models(args, cfg, reg):
    p = reg.get(args.name)
    if not p:
        say(red("Noma'lum provider: %s. run `orkestr providers`." % args.name))
        return 2
    if not p.available():
        say(yellow("%s has no key or its server is offline." % args.name))
        return 1
    try:
        names = p.list_models(cfg["timeout"])
    except ProviderError as e:
        say(red("✗ %s: %s" % (args.name, str(e)[:160])))
        hint = explain_error(e)
        if hint:
            say(yellow("→ " + hint))
        return 1
    if args.filter:
        names = [n for n in names if args.filter.lower() in n.lower()]
    say(bold("%s: %d models" % (args.name, len(names))) + dim("  (current: %s)" % p.model))
    for n in names:
        say("  " + n)
    say(dim("Override: export ORKESTR_MODEL_%s=\"model-nomi\"  or in config.json \"model\"" % re.sub(r"\W", "_", args.name.upper())))
    return 0


def cmd_usage(args, cfg, reg):
    data = load_usage()
    if not data:
        say("No usage recorded yet.")
        return 0
    prices = cfg.get("prices", {})
    days = sorted(data)[-7:]
    for day in reversed(days):
        tot_in = tot_out = 0
        cost = 0.0
        unknown = False
        say(bold(day))
        for name, e in sorted(data[day].items()):
            c = price_cost(prices, name, e["tin"], e["tout"])
            if c is None:
                unknown = True
            else:
                cost += c
            say("  %-11s %4d requests  %8d → %-8d %s" % (name, e["calls"], e["tin"], e["tout"],
                                                      ("$%.4f" % c) if c is not None else dim("narx noma'lum")))
            tot_in += e["tin"]
            tot_out += e["tout"]
        extra = ("  ≈ $%.4f%s" % (cost, " + noma'lum" if unknown else "")) if prices else ""
        say("  " + dim("jami %d → %d%s" % (tot_in, tot_out, extra)))
    dl = int(cfg.get("daily_token_limit") or 0)
    if dl:
        say("")
        say("Daily limit: %d tokens; used today: %d" % (dl, today_tokens()))
    if not prices:
        say(dim("For cost tracking to config.json \"prices\": {\"gemini\": [input, output]} (USD/1M token) add it."))
    return 0


def cmd_cache(args, cfg, reg):
    if args.action == "clear":
        say(green("✓") + " Cleared cache: %d entries" % cache_clear())
    else:
        d = cache_dir()
        files = list(d.glob("*.json")) if d.exists() else []
        say("Cache: %d entries, %d KB  %s" % (len(files), sum(f.stat().st_size for f in files) // 1024, dim(str(d))))
    return 0


def converse(chain, system, messages, cfg, stream=False):
    """Qaytaradi: (reply, provider, secs, matn_ekranga_chiqarildimi)."""
    retries, delay = cfg.get("retries", 0), cfg.get("retry_delay", 0)
    if not stream:
        reply, p, _, secs = call_chain(chain, system, messages, cfg["timeout"], cfg["cooldown"], retries, delay)
        return reply, p, secs, False

    def emit(t):
        sys.stdout.write(t)
        sys.stdout.flush()

    reply, p, _, secs = stream_chain(chain, system, messages, cfg["timeout"], cfg["cooldown"],
                                     retries, delay, emit)
    sys.stdout.write("\n")
    return reply, p, secs, True


def _want_stream(args):
    if getattr(args, "no_stream", False):
        return False
    return bool(getattr(args, "stream", False)) or sys.stdout.isatty()


def cmd_ask(args, cfg, reg):
    prompt = " ".join(args.prompt)
    if prompt == "-":
        prompt = sys.stdin.read()
    if args.cache:
        cfg["cache"] = True
    files = []
    try:
        prompt, files = expand_file_refs(prompt, cfg.get("max_file_kb", 200))
        if args.file:
            prompt, info = attach_files(prompt, args.file, cfg.get("max_file_kb", 200))
            files += ["%s (%d KB)" % i for i in info]
    except ContextError as e:
        say(red("✗ " + str(e)))
        return 2
    why = over_budget(cfg)
    if why:
        say(yellow("Stopped: " + why))
        return 1
    tier = "hard" if args.hard else "easy"
    task = {"text": prompt, "tier": tier, "forced": args.provider}
    chain = chain_for(task, reg, cfg)
    if not chain:
        say(yellow("No provider is ready. run `orkestr providers`."))
        return 1
    if files:
        say(dim("Files to be sent: " + ", ".join(files)))
    messages = [{"role": "user", "content": prompt}]
    key = cache_key(CHAT_SYSTEM, messages, "%s|%s" % (tier, args.provider)) if cfg.get("cache") else None
    hit = cache_get(key) if key else None
    if hit:
        say(hit["text"])
        say(dim("— from cache (%s, %s)" % (hit["provider"], hit["model"])))
        return 0
    try:
        reply, p, secs, printed = converse(chain, CHAT_SYSTEM, messages, cfg, _want_stream(args))
    except AllFailed as e:
        for n, msg in e.attempts:
            say(red("✗ %s: %s" % (n, msg)))
        return 1
    if not printed:
        say(reply.text)
    if key:
        cache_put(key, reply.text, p.name, p.model)
    say(dim("— %s (%s), %.1fs, tokens %d → %d" % (p.name, p.model, secs, reply.tin, reply.tout)))
    return 0


def cmd_chat(args, cfg, reg):
    tier = "hard" if args.hard else "easy"
    forced = args.provider
    history = []
    say(bold("orkestr chat") + dim("  /hard /easy /use <nom> /clear /quit   |  @file.py = include file contents"))
    while True:
        try:
            line = input(bold("you> ")).strip()
        except (EOFError, KeyboardInterrupt):
            say("")
            break
        if not line:
            continue
        if line in ("/q", "/quit", "/exit"):
            break
        if line == "/clear":
            history = []
            say(dim("conversation cleared"))
            continue
        if line in ("/hard", "/easy"):
            tier, forced = line[1:], None
            say(dim("tier: %s" % tier))
            continue
        if line.startswith("/use "):
            name = line[5:].strip()
            if name in reg:
                forced = name
                say(dim("provider: %s" % name))
            else:
                say(red("Unknown: %s" % name))
            continue
        try:
            line, files = expand_file_refs(line, cfg.get("max_file_kb", 200))
        except ContextError as e:
            say(red("✗ " + str(e)))
            continue
        if files:
            say(dim("Files to be sent: " + ", ".join(files)))
        why = over_budget(cfg)
        if why:
            say(yellow("Stopped: " + why))
            continue
        history.append({"role": "user", "content": line})
        history = history[-20:]  # token tejash
        chain = chain_for({"text": line, "tier": tier, "forced": forced}, reg, cfg)
        if not chain:
            say(yellow("No provider is ready."))
            history.pop()
            continue
        try:
            reply, p, secs, printed = converse(chain, CHAT_SYSTEM, history, cfg, _want_stream(args))
        except AllFailed as e:
            for n, msg in e.attempts:
                say(red("✗ %s: %s" % (n, msg)))
            history.pop()
            continue
        history.append({"role": "assistant", "content": reply.text})
        if not printed:
            say(reply.text)
        say(dim("— %s, %.1fs" % (p.name, secs)))
    return 0


def cmd_plan(args, cfg, reg):
    if args.demo:
        cfg = demo_config()
        reg = build_registry(cfg)
    goal = " ".join(args.goal).strip()
    out = Path(args.out)
    if out.exists() and not args.force:
        say(red("%s already exists. Use add --force or choose another name with --out." % out))
        return 2
    why = over_budget(cfg)
    if why:
        say(yellow("Stopped: " + why))
        return 1
    chain = chain_for({"text": goal, "tier": "hard", "forced": args.provider}, reg, cfg)
    if not chain:
        say(yellow("No provider is ready. run `orkestr providers`."))
        return 1
    try:
        reply, p, _, secs = call_chain(chain, PLAN_SYSTEM.format(n=args.n),
                                       [{"role": "user", "content": goal}], cfg["timeout"], cfg["cooldown"],
                                       cfg.get("retries", 0), cfg.get("retry_delay", 0))
    except AllFailed as e:
        for n, msg in e.attempts:
            say(red("✗ %s: %s" % (n, msg)))
        return 1
    tasks = parse_plan(reply.text, args.n)
    if not tasks:
        say(red("The model did not return a usable plan. Clarify the goal and try again."))
        return 1
    header = "# Reja: %s\n# Tuzdi: %s (%s). Tahrirlang, so'ng: orkestr run %s\n" % (
        " ".join(goal.split())[:150], p.name, p.model, out)
    out.write_text(header + "\n".join(tasks) + "\n", encoding="utf-8")
    say(bold("%d  tasks" % len(tasks)) + dim("  (%s, %.1fs) → %s" % (p.name, secs, out)))
    for i, t in enumerate(tasks, 1):
        say("  %d. %s" % (i, task_preview(t, 90)))
    if args.run:
        argv = ["run", str(out)]
        if args.review:
            argv.append("--review")
        if args.demo:
            argv.append("--demo")
        return COMMANDS["run"](build_parser().parse_args(argv), cfg, reg)
    say(dim("Next: orkestr run %s%s" % (out, " --review" if args.review else "")))
    return 0


def cmd_run(args, cfg, reg):
    if args.demo:
        cfg = demo_config()
        reg = build_registry(cfg)
    if args.cache:
        cfg["cache"] = True
    if args.smart:
        cfg["smart_classify"] = True
    path = Path(args.file)
    if not path.exists():
        say(red("%s not found. `orkestr init` creates a sample file." % path))
        return 2
    lines = read_tasks(path)
    if not lines:
        say(yellow("Task list is empty."))
        return 2
    set_run_budget(args.max_tokens)
    jobs = args.jobs or cfg["jobs"]
    say(bold("%d tasks, %d parallel" % (len(lines), jobs)) + (dim("  (demo)") if args.demo else "")
        + (dim("  byudjet: %d token" % args.max_tokens) if args.max_tokens else ""))
    t0 = time.time()
    results = run_tasks(lines, reg, cfg, jobs, args.review)
    meta = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"), "file": str(path),
            "secs": round(time.time() - t0, 1), "review": bool(args.review)}
    out = Path(args.out)
    out.write_text(build_report(results, meta), encoding="utf-8")
    save_run(results, meta)
    ok = sum(1 for r in results if r["status"] == "ok")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    tin = sum(r["tin"] + ((r["review"] or {}).get("tin", 0)) for r in results)
    tout = sum(r["tout"] + ((r["review"] or {}).get("tout", 0)) for r in results)
    cost_txt = ""
    if cfg.get("prices"):
        cost = 0.0
        for r in results:
            if r["provider"]:
                cost += price_cost(cfg["prices"], r["provider"], r["tin"], r["tout"]) or 0.0
            rv = r["review"]
            if rv:
                cost += price_cost(cfg["prices"], rv["provider"], rv.get("tin", 0), rv.get("tout", 0)) or 0.0
        cost_txt = ", ≈ $%.4f" % cost
    say("")
    say("%s %d/%d succeeded, %.1fs, tokens %d → %d%s" % (
        green("Tayyor:") if ok == len(results) else yellow("Tayyor:"), ok, len(results),
        meta["secs"], tin, tout, cost_txt))
    if skipped:
        say(yellow("%d  tasks skipped because of the budget " % skipped)
            + dim("(ishlayotganlar chegaradan biroz oshib ketishi mumkin)"))
    say("Report: %s  %s" % (bold(str(out)), dim("← upload this file to Claude or use --review")))
    return 0 if ok == len(results) else 1


def cmd_runs(args, cfg, reg):
    d = runs_dir()
    files = sorted(d.glob("*.json"))[-10:] if d.exists() else []
    if not files:
        say("No runs recorded yet.")
        return 0
    g_in = g_out = 0
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        rs = data["results"]
        ok = sum(1 for r in rs if r["status"] == "ok")
        tin = sum(r.get("tin", 0) + (r.get("review") or {}).get("tin", 0) for r in rs)
        tout = sum(r.get("tout", 0) + (r.get("review") or {}).get("tout", 0) for r in rs)
        g_in += tin
        g_out += tout
        say("%s  %d/%d ok  %8d → %-7d %s" % (f.stem, ok, len(rs), tin, tout, dim(data["meta"].get("file", ""))))
    say(dim("Total (shown runs): tokens %d → %d. Details: orkestr usage" % (g_in, g_out)))
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="orkestr", description="Ko'p AI'li terminal orkestratori")
    ap.add_argument("--version", action="version", version="orkestr " + VERSION)
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("init", help="create configuration files")

    k = sub.add_parser("keys", help="manage API keys")
    k.add_argument("action", choices=["set", "list", "remove"])
    k.add_argument("name", nargs="?")
    k.add_argument("--keychain", action="store_true", help="(set) save to macOS Keychain")

    sub.add_parser("providers", help="show provider status")

    p = sub.add_parser("ping", help="test provider connectivity")
    p.add_argument("name", nargs="?")

    m = sub.add_parser("models", help="list available provider models")
    m.add_argument("name")
    m.add_argument("--filter", help="filter models by name")

    a = sub.add_parser("ask", help="ask one question")
    a.add_argument("prompt", nargs="+")
    a.add_argument("--hard", action="store_true", help="start with the hard tier")
    a.add_argument("--provider", help="force this provider")
    a.add_argument("--file", "-f", action="append", help="include file contents (repeatable)")
    a.add_argument("--cache", action="store_true", help="same requestsga from cache javob")
    a.add_argument("--stream", action="store_true", help="stream the response")
    a.add_argument("--no-stream", action="store_true", help="wait for the complete response")

    c = sub.add_parser("chat", help="interactive chat")
    c.add_argument("--hard", action="store_true")
    c.add_argument("--provider")
    c.add_argument("--stream", action="store_true")
    c.add_argument("--no-stream", action="store_true")

    r = sub.add_parser("run", help="run tasks from a file")
    r.add_argument("file", nargs="?", default="tasks.txt")
    r.add_argument("--out", default="hisobot.md")
    r.add_argument("--jobs", type=int)
    r.add_argument("--review", action="store_true", help="ask another AI to review each result")
    r.add_argument("--demo", action="store_true", help="offline demo mode")
    r.add_argument("--max-tokens", type=int, default=0, help="token budget for this run")
    r.add_argument("--cache", action="store_true", help="reuse cached task results")
    r.add_argument("--smart", action="store_true", help="classify unmarked short tasks with an inexpensive AI")

    pl = sub.add_parser("plan", help="split a goal into tasks")
    pl.add_argument("goal", nargs="+")
    pl.add_argument("--n", type=int, default=8, help="maximum number of tasks")
    pl.add_argument("--out", default="tasks.txt")
    pl.add_argument("--force", action="store_true", help="overwrite an existing file")
    pl.add_argument("--run", action="store_true", help="run immediately after planning")
    pl.add_argument("--review", action="store_true")
    pl.add_argument("--provider")
    pl.add_argument("--demo", action="store_true", help="offline demo")

    sub.add_parser("runs", help="recent runs")
    sub.add_parser("usage", help="token and cost usage by day")
    ch = sub.add_parser("cache", help="response cache")
    ch.add_argument("action", choices=["info", "clear"], nargs="?", default="info")
    return ap


COMMANDS = {"init": cmd_init, "keys": cmd_keys, "providers": cmd_providers, "ping": cmd_ping,
            "models": cmd_models, "ask": cmd_ask, "chat": cmd_chat, "run": cmd_run, "plan": cmd_plan,
            "runs": cmd_runs, "usage": cmd_usage, "cache": cmd_cache}


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0
    cfg = load_config()
    reg = build_registry(cfg)
    try:
        return COMMANDS[args.cmd](args, cfg, reg)
    except KeyboardInterrupt:
        say(dim("\nstopped"))
        return 130


if __name__ == "__main__":
    sys.exit(main())
