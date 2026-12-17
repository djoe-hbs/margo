"""Gemini support: API keys in the Windows Credential Manager, automatic fallback between keys,
and a small JSON-mode client used by the AI-assisted rules (rules/ai_assist.py).

Keys are never written to settings.json or the logs. settings.json only keeps their order,
a label and the last four characters, so the UI can show and reorder them.

Fallback: keys are tried in the user's order. A key that is rejected (invalid, disabled,
leaked) is skipped for the rest of the session; a key that hits its quota or rate limit
cools down for the time Google asks for (or 60 s); server errors and time-outs move on
to the next key. If every key fails, the AI rule reports the error and the run continues.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from typing import Optional

from console import con

BASE_URL = os.environ.get("MARGO_GEMINI_BASE", "https://generativelanguage.googleapis.com").rstrip("/")
DEFAULT_MODEL = "gemini-3.5-flash-lite"
OLD_DEFAULTS = {"gemini-2.5-flash"}          # earlier defaults, upgraded unless the user picked them
MODEL_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{1,80}$")
CRED_PREFIX = "Margo/Gemini/"
TIMEOUT = 120
BACKOFF = 2         # first wait in seconds; doubles each round
ROUNDS = 4          # passes through the key list when every key is only briefly unavailable


class AIError(Exception):
    """Raised when no key could serve the request (or the request itself is wrong)."""


class AIBadAnswer(AIError):
    """Gemini answered, but the answer is unusable (blocked, cut off, not JSON). Splitting the batch may help."""


class AICancelled(Exception):
    pass


# ---------------------------------------------------------------------------------------------- key storage
class CredStore:
    """Windows Credential Manager (per user, encrypted by Windows)."""

    def __init__(self):
        import win32cred  # noqa: F401  (pywin32)
        import win32timezone  # noqa: F401  CredRead needs it to convert timestamps; must be bundled in the exe
        self.wc = win32cred

    def get(self, kid: str) -> Optional[str]:
        try:
            c = self.wc.CredRead(CRED_PREFIX + kid, self.wc.CRED_TYPE_GENERIC, 0)
        except Exception as e:
            if getattr(e, "winerror", None) == 1168:      # ERROR_NOT_FOUND: really not stored
                return None
            con.error(f"Couldn't read a key from Windows Credential Manager: {type(e).__name__}: {e}", "Gemini")
            return None
        blob = c.get("CredentialBlob") or b""
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)

    def set(self, kid: str, key: str):
        self.wc.CredWrite({"Type": self.wc.CRED_TYPE_GENERIC, "TargetName": CRED_PREFIX + kid,
                           "UserName": "Margo", "CredentialBlob": key, "Comment": "Margo – Gemini API key",
                           "Persist": self.wc.CRED_PERSIST_LOCAL_MACHINE}, 0)

    def delete(self, kid: str):
        try:
            self.wc.CredDelete(CRED_PREFIX + kid, self.wc.CRED_TYPE_GENERIC, 0)
        except Exception:
            pass


class MemoryStore:
    """For tests and the demo window."""

    def __init__(self):
        self.d = {}

    def get(self, kid):
        return self.d.get(kid)

    def set(self, kid, key):
        self.d[kid] = key

    def delete(self, kid):
        self.d.pop(kid, None)


def hint(key: str) -> str:
    return "…" + key[-4:] if len(key) >= 8 else "…"


# ---------------------------------------------------------------------------------------------- service
class GeminiService:
    def __init__(self, settings: dict, save=None, store=None):
        self.settings = settings
        self._save = save or (lambda: None)
        self.store = store if store is not None else CredStore()
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.status: dict = {}       # key id -> {"state": ok|limited|invalid|error|untested, "until": ts, "msg": str}
        self.models: list = []
        cfg = self.cfg
        cfg.setdefault("enabled", False)
        cfg.setdefault("model", DEFAULT_MODEL)
        cfg.setdefault("keys", [])
        if cfg.get("model") in OLD_DEFAULTS and not cfg.get("model_chosen"):
            cfg["model"] = DEFAULT_MODEL

    # -------------------------------------------------------------- config
    @property
    def cfg(self) -> dict:
        return self.settings.setdefault("ai", {})

    def save(self):
        self._save()

    def keys(self) -> list:
        return list(self.cfg.get("keys") or [])

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled"))

    @property
    def model(self) -> str:
        return self.cfg.get("model") or DEFAULT_MODEL

    def ready(self) -> bool:
        return self.enabled and bool(self.keys())

    def public(self) -> dict:
        """What the UI may see (never the keys themselves)."""
        now = time.time()
        out = []
        for n, k in enumerate(self.keys()):
            st = dict(self.status.get(k["id"]) or {"state": "untested"})
            if st.get("state") == "limited" and st.get("until", 0) <= now:
                st = {"state": "ok", "msg": "limit window passed"}
            if st.get("until"):
                st["wait"] = max(0, int(st["until"] - now))
            out.append({"id": k["id"], "label": k.get("label") or f"Key {n + 1}", "hint": k.get("hint", ""), **st})
        return {"enabled": self.enabled, "model": self.model, "keys": out, "models": self.models,
                "ready": self.ready()}

    def add_key(self, key: str, label: str = "") -> dict:
        key = (key or "").strip().strip('"').strip("'")
        if not key or len(key) < 20 or re.search(r"\s", key):
            raise AIError("That doesn't look like an API key (keys are one long word, e.g. starting with AIza).")
        with self.lock:
            for k in self.keys():
                if self.store.get(k["id"]) == key:
                    raise AIError(f"This key is already in the list ({k.get('label') or k['hint']}).")
            kid = uuid.uuid4().hex[:10]
            self.store.set(kid, key)
            keys = self.keys()
            keys.append({"id": kid, "label": (label or "").strip()[:40], "hint": hint(key)})
            self.cfg["keys"] = keys
            self.save()
        con.ok(f"Added API key {hint(key)} as fallback #{len(keys)}", "Gemini")
        return self.public()

    def remove_key(self, kid: str) -> dict:
        with self.lock:
            keys = [k for k in self.keys() if k["id"] != kid]
            gone = [k for k in self.keys() if k["id"] == kid]
            self.cfg["keys"] = keys
            self.store.delete(kid)
            self.status.pop(kid, None)
            self.save()
        if gone:
            con.info(f"Removed API key {gone[0].get('hint', '')}", "Gemini")
        return self.public()

    def move_key(self, kid: str, delta: int) -> dict:
        with self.lock:
            keys = self.keys()
            i = next((n for n, k in enumerate(keys) if k["id"] == kid), None)
            if i is not None:
                j = max(0, min(len(keys) - 1, i + int(delta)))
                keys.insert(j, keys.pop(i))
                self.cfg["keys"] = keys
                self.save()
        return self.public()

    def rename_key(self, kid: str, label: str) -> dict:
        with self.lock:
            keys = self.keys()
            for k in keys:
                if k["id"] == kid:
                    k["label"] = (label or "").strip()[:40]
            self.cfg["keys"] = keys
            self.save()
        return self.public()

    def set_options(self, enabled=None, model=None) -> dict:
        with self.lock:
            if enabled is not None:
                self.cfg["enabled"] = bool(enabled)
                con.info("AI assist " + ("turned on" if enabled else "turned off"), "Gemini")
            if model is not None:
                m = str(model).strip().replace("models/", "") or DEFAULT_MODEL
                if not MODEL_RX.match(m):
                    raise AIError(f"“{m}” is not a valid model name (letters, digits, dots and dashes, e.g. {DEFAULT_MODEL}).")
                self.cfg["model"] = m
                self.cfg["model_chosen"] = True
                if self.models and m not in self.models:
                    con.warn(f"Model set to {m} – not in the list your keys reported; Test keys to check it.", "Gemini")
                else:
                    con.info(f"Model set to {m}", "Gemini")
            self.save()
        return self.public()

    # -------------------------------------------------------------- HTTP
    def _http(self, method: str, path: str, key: str, body: Optional[dict] = None):
        url = f"{BASE_URL}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key,
                                              "User-Agent": "Margo/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read().decode("utf-8") or "{}")
            except Exception:
                payload = {}
            return e.code, payload

    @staticmethod
    def classify(code: int, payload: dict) -> tuple:
        """-> (kind, message, retry_after_seconds). kind: ok | limited | invalid | model | request | transient"""
        if 200 <= code < 300:
            return "ok", "", 0
        err = (payload or {}).get("error") or {}
        msg = err.get("message") or f"HTTP {code}"
        status = err.get("status", "")
        reasons = {d.get("reason") for d in err.get("details") or [] if isinstance(d, dict)}
        retry = 0
        for d in err.get("details") or []:
            if isinstance(d, dict) and "retryDelay" in d:
                m = re.match(r"([\d.]+)s", str(d["retryDelay"]))
                if m:
                    retry = float(m.group(1))
        if code == 429 or status == "RESOURCE_EXHAUSTED":
            return "limited", msg, retry or 60
        if code in (401, 403) or "API_KEY_INVALID" in reasons or "API key" in msg and code == 400 \
                or status in ("PERMISSION_DENIED", "UNAUTHENTICATED"):
            return "invalid", msg, 0
        if code == 404:
            return "model", msg, 0
        if code == 400:
            return "request", msg, 0
        return "transient", msg, 5

    def _mark(self, kid, state, msg="", wait=0):
        with self.lock:
            st = {"state": state, "msg": msg[:200]}
            if wait:
                st["until"] = time.time() + wait
            self.status[kid] = st

    def call(self, method: str, path: str, body: Optional[dict] = None, purpose: str = "request"):
        """Send a request with the first usable key, falling back through the list."""
        keys = self.keys()
        if not keys:
            raise AIError("No Gemini API key. Add one in Settings → AI assist.")
        last = ""
        for rnd in range(ROUNDS):
            transient_only = True
            tried = 0
            offline = None          # True while every attempt this round failed to reach Google at all
            for n, k in enumerate(keys):
                if self.cancel.is_set():
                    raise AICancelled()
                kid, label = k["id"], k.get("label") or f"Key {n + 1}"
                st = self.status.get(kid) or {}
                if st.get("state") == "invalid":
                    continue
                if st.get("state") in ("limited", "error") and st.get("until", 0) > time.time():
                    continue
                key = self.store.get(kid)
                if not key:
                    self._mark(kid, "error", "couldn't read this key from Windows Credential Manager – remove and add it again")
                    con.error(f"{label} ({k.get('hint')}) couldn't be read from Windows Credential Manager", "Gemini")
                    continue
                t0 = time.time()
                tried += 1
                try:
                    code, payload = self._http(method, path, key, body)
                except Exception as e:      # network down, DNS, timeout, TLS
                    code, payload = 0, {"error": {"message": f"{type(e).__name__}: {e}"}}
                    unreachable = not isinstance(e, TimeoutError) and "timed out" not in str(e)
                    offline = unreachable if offline is None else (offline and unreachable)
                else:
                    offline = False
                kind, msg, wait = self.classify(code, payload) if code else ("transient", payload["error"]["message"], 10)
                if kind == "ok":
                    self._mark(kid, "ok")
                    return payload, label, time.time() - t0
                last = f"{label}: {msg}"
                if kind == "limited":
                    transient_only = False
                    self._mark(kid, "limited", msg, wait)
                    con.warn(f"{label} ({k.get('hint')}) hit its limit – resting {int(wait)} s. "
                             f"{'Trying the next key.' if n + 1 < len(keys) else ''}", "Gemini")
                elif kind == "invalid":
                    transient_only = False
                    self._mark(kid, "invalid", msg)
                    con.error(f"{label} ({k.get('hint')}) was rejected: {msg[:140]}"
                              f"{' – trying the next key.' if n + 1 < len(keys) else ''}", "Gemini")
                elif kind == "model":
                    raise AIError(f"Model “{self.model}” is not available: {msg[:160]}. Pick another model in Settings.")
                elif kind == "request":
                    raise AIError(f"Gemini refused the {purpose}: {msg[:200]}")
                else:
                    # an unreachable network is not the key's fault: don't make the key rest
                    self._mark(kid, "error", msg, 0 if (code == 0 and offline) else wait)
                    con.warn(f"{label} ({k.get('hint')}) failed ({msg[:120]}) – trying the next key.", "Gemini")
            # every usable key failed: if they are only overloaded / cooling down briefly, wait and retry
            # (Google's "model is overloaded" 503s usually clear within seconds)
            waits = [(self.status.get(k["id"]) or {}).get("until", 0) - time.time() for k in keys
                     if (self.status.get(k["id"]) or {}).get("state") in ("limited", "error")]
            soon = min([w for w in waits if w > 0], default=None)
            if not tried and (soon is None or soon > 20):
                break               # nothing could be tried (keys invalid or resting long): waiting won't help
            if offline and rnd >= 1:
                raise AIError("Can't reach Google's Gemini service. Check the internet connection (or proxy/firewall) "
                              "and try again.")
            if rnd < ROUNDS - 1 and (transient_only or (soon is not None and soon <= 20)):
                pause = min(max(soon or 0, BACKOFF * 2 ** rnd), 20)
                con.info(f"All keys busy – retrying in {int(pause)} s (attempt {rnd + 2} of {ROUNDS})", "Gemini")
                end = time.time() + pause
                while time.time() < end:
                    if self.cancel.is_set():
                        raise AICancelled()
                    time.sleep(0.25)
                continue
            break
        if all((self.status.get(k["id"]) or {}).get("state") == "invalid" for k in keys):
            raise AIError(("The Gemini key was" if len(keys) == 1 else "Every Gemini key was") +
                          " rejected by Google as not valid. Check or replace it in Settings → AI assist."
                          + (f" ({last})" if last else ""))
        raise AIError("All Gemini keys failed. " + (last or "No usable key (all invalid or resting)."))

    # -------------------------------------------------------------- public calls
    def test_keys(self) -> dict:
        """Check every key with a free ListModels call and refresh the model list."""
        con.info(f"Testing {len(self.keys())} key(s)…", "Gemini")
        models = None
        for n, k in enumerate(self.keys()):
            label = k.get("label") or f"Key {n + 1}"
            key = self.store.get(k["id"])
            if not key:
                self._mark(k["id"], "error", "couldn't read this key from Windows Credential Manager – remove and add it again")
                con.error(f"{label} ({k.get('hint')}) couldn't be read from Windows Credential Manager", "Gemini")
                continue
            try:
                code, payload = self._http("GET", "/v1beta/models?pageSize=200", key)
            except Exception as e:
                code, payload = 0, {"error": {"message": str(e)}}
            kind, msg, wait = self.classify(code, payload) if code else ("transient", payload["error"]["message"], 10)
            if kind == "ok":
                self._mark(k["id"], "ok")
                con.ok(f"{label} ({k.get('hint')}) works", "Gemini")
                if models is None:
                    models = [m for m in payload.get("models", [])
                              if "generateContent" in (m.get("supportedGenerationMethods") or [])
                              and "gemini" in m.get("name", "")]
            else:
                self._mark(k["id"], {"limited": "limited", "invalid": "invalid"}.get(kind, "error"), msg, wait)
                (con.warn if kind == "limited" else con.error)(f"{label} ({k.get('hint')}): {msg[:160]}", "Gemini")
        if models is not None:
            skip = re.compile(r"image|tts|audio|live|embedding|vision|aqa|learnlm|robotics|computer", re.I)
            self.models = sorted({m["name"].replace("models/", "") for m in models if not skip.search(m["name"])},
                                 key=_model_rank)
            if self.models and self.model not in self.models:
                con.warn(f"Model “{self.model}” is not offered to these keys; choose one from the list.", "Gemini")
        return self.public()

    def generate_json(self, system: str, prompt: str, schema: Optional[dict], temperature: float = 0.1) -> tuple:
        """-> (parsed JSON, key label, seconds). Raises AIBadAnswer for unusable answers, AIError otherwise."""
        gen = {"temperature": temperature, "maxOutputTokens": 8192, "responseMimeType": "application/json"}
        if schema:
            gen["responseSchema"] = schema
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": gen}
        path = f"/v1beta/models/{self.model}:generateContent"
        try:
            payload, label, secs = self.call("POST", path, body, "request")
        except AIError as e:
            # some models reject structured output: retry once with plain JSON instructions
            if schema and re.search(r"schema|response_?mime|responseMimeType|JSON mode", str(e), re.I):
                con.warn(f"{self.model} does not accept a response schema – retrying without it", "Gemini")
                gen.pop("responseSchema", None)
                gen.pop("responseMimeType", None)
                body["contents"][0]["parts"][0]["text"] = prompt + "\n\nAnswer with JSON only, no prose."
                payload, label, secs = self.call("POST", path, body, "request")
            else:
                raise
        cands = payload.get("candidates") or []
        if not cands:
            why = (payload.get("promptFeedback") or {}).get("blockReason", "no answer")
            raise AIBadAnswer(f"Gemini returned no answer ({why}).")
        c = cands[0]
        finish = c.get("finishReason")
        text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
        if finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION") and not text.strip():
            raise AIBadAnswer(f"Gemini declined this text ({finish}).")
        data = _parse_json(text)
        if data is None:
            raise AIBadAnswer("Gemini's answer was cut off." if finish == "MAX_TOKENS" else "Gemini's answer was not valid JSON.")
        if finish not in (None, "STOP"):
            con.warn(f"Answer ended with {finish} – some suggestions may be missing", "Gemini")
        return data, label, secs


def _parse_json(text: str):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    for cand in (t, (re.search(r"\{.*\}", t, re.S) or [None])[0]):
        if not cand:
            continue
        try:
            v = json.loads(cand)
        except Exception:
            continue
        if isinstance(v, list):
            v = {"items": v}
        if isinstance(v, dict):
            return v
    return None


def _model_rank(name: str):
    """Newest stable 'flash' first, then pro, then lite / previews."""
    v = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    ver = float(v.group(1)) if v else 0
    kind = 0 if "flash" in name and "lite" not in name else 1 if "pro" in name else 2
    pre = 1 if re.search(r"preview|exp|latest", name) else 0
    return (pre, kind, -ver, name)


service: Optional[GeminiService] = None      # set by the GUI at start-up


def get() -> Optional[GeminiService]:
    return service
