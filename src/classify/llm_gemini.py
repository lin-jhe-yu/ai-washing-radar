"""Gemini LLM classifier: prompt, request, parsing, retries, response cache and usage log.

Plain HTTPS with urllib (standard library only). The key is read from the environment variable GEMINI_API_KEY and
is never printed, logged or written. All request fields live in build_request_body(); the fields were not fully
verified in the documentation, so that is the one function to correct after the first --measure run.
Run scripts from the repository root.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request

HOST = "https://generativelanguage.googleapis.com"
PATH_TEMPLATE = "/v1beta/models/{model}:generateContent"
KEY_ENV = "GEMINI_API_KEY"
LABELS = ("concrete", "vague", "risk")
PROMPT_PATH = "src/classify/prompts/llm_v1.txt"
CACHE_DIR = "data/llm_cache"  # git-ignored
USAGE_LOG = "data/llm_usage.jsonl"  # git-ignored

MODEL_FLASH = "gemini-3.8-flash"
MODEL_LITE = "gemini-3.5-flash-lite"
# Roles: the primary model is the one the decision rule applies to. gemini-3.5-flash-lite became primary for availability
# (docs/decisions.md, Amendment 4); gemini-3.8-flash is an extra report if it becomes available.
PRIMARY = MODEL_LITE
SECONDARY = MODEL_FLASH
# Lowest thinking level the documentation lists for each model; thinking cannot be turned off.
THINKING_LEVEL = {MODEL_FLASH: "low", MODEL_LITE: "minimal"}
TEMPERATURE = 0  # may be silently ignored on newer models
MAX_OUTPUT_TOKENS = 2048  # thinking tokens count against it
TIMEOUT_S = 60

MAX_RETRIES = 5  # retries after the first attempt, on HTTP 429 and 5xx and network errors
BACKOFF_BASE_S = 2.0
BACKOFF_CAP_S = 60.0
INVALID_RETRIES = 1  # an invalid output is requested once more


class ApiError(Exception):
    """An HTTP or network failure. The message never contains the key."""

    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message


class StopRun(Exception):
    """Raised when calls keep failing and the run must stop."""


def load_prompt(path=PROMPT_PATH):
    text = open(path, encoding="utf-8").read()
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_request_body(prompt, sentence, model, use_schema=True):
    """The exact JSON body of one generateContent call (no key inside)."""
    gen = {"temperature": TEMPERATURE, "maxOutputTokens": MAX_OUTPUT_TOKENS,
           "thinkingConfig": {"thinkingLevel": THINKING_LEVEL[model]}}
    if use_schema:
        gen["responseMimeType"] = "application/json"
        gen["responseJsonSchema"] = {"type": "object",
                                     "properties": {"label": {"type": "string", "enum": list(LABELS)}},
                                     "required": ["label"]}
    return {"systemInstruction": {"parts": [{"text": prompt}]},
            "contents": [{"role": "user", "parts": [{"text": sentence}]}],
            "generationConfig": gen}


def request_url(model):
    return HOST + PATH_TEMPLATE.format(model=model)


def parse_label(text):
    """Strict parser. Accepts {"label": "<label>"} or a reply that contains exactly one of the three label words
    (whole word, any case, other words allowed only if they are not labels). Anything else returns None."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = text.strip()
    try:
        obj = json.loads(t)
        if isinstance(obj, dict):
            v = obj.get("label")
            return v.strip().lower() if isinstance(v, str) and v.strip().lower() in LABELS else None
        if isinstance(obj, str):
            t = obj
    except ValueError:
        pass
    found = {w for w in re.findall(r"[a-z]+", t.lower()) if w in LABELS}
    return found.pop() if len(found) == 1 else None


def extract_text(resp):
    try:
        parts = resp["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (KeyError, IndexError, TypeError):
        return ""


def extract_usage(resp):
    u = resp.get("usageMetadata", {}) if isinstance(resp, dict) else {}
    return {"input": int(u.get("promptTokenCount", 0) or 0), "output": int(u.get("candidatesTokenCount", 0) or 0),
            "thinking": int(u.get("thoughtsTokenCount", 0) or 0)}


def http_transport(url, body, key):
    """POST the body as JSON; return the parsed response. Raises ApiError (message scrubbed of the key)."""
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(raw)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = raw[:500]
        raise ApiError(e.code, msg.replace(key, "<key>")) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ApiError(0, f"network error: {type(e).__name__}") from None


class GeminiClassifier:
    """classify(sentence) -> dict(label or None, cached, usage, attempts).

    transport and sleep are injectable so that tests need no network and no waiting.
    """

    def __init__(self, model, prompt, use_schema=True, pace_s=6.0, transport=http_transport, sleep=time.sleep,
                 cache_dir=CACHE_DIR, usage_log=USAGE_LOG, key=None, max_retries=MAX_RETRIES):
        self.model, self.prompt, self.use_schema, self.pace_s = model, prompt, use_schema, pace_s
        self.prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        self.transport, self.sleep = transport, sleep
        self.cache_dir, self.usage_log = cache_dir, usage_log
        self._key, self.max_retries = key, max_retries
        self.calls = 0  # network calls made by this object

    def _key_value(self):
        key = self._key or os.environ.get(KEY_ENV, "")
        if not key:
            raise StopRun(f"environment variable {KEY_ENV} is not set")
        return key

    def _cache_path(self, sentence):
        mode = "schema" if self.use_schema else "noschema"
        h = hashlib.sha256("\n".join([self.model, self.prompt_hash, mode, sentence]).encode("utf-8")).hexdigest()
        return os.path.join(self.cache_dir, self.model, h + ".json")

    def _post_with_retries(self, sentence):
        url, key = request_url(self.model), self._key_value()
        body = build_request_body(self.prompt, sentence, self.model, self.use_schema)
        for attempt in range(self.max_retries + 1):
            if self.calls:  # pace every call except the first one of this object
                self.sleep(self.pace_s)
            self.calls += 1
            try:
                return self.transport(url, body, key)
            except ApiError as e:
                retryable = e.status == 429 or e.status >= 500 or e.status == 0
                if not retryable:
                    raise
                if attempt == self.max_retries:
                    raise StopRun(f"{self.max_retries + 1} attempts failed, last error: {e}") from None
                self.sleep(min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** attempt))

    def _log_usage(self, usage, label, finish):
        if not self.usage_log:
            return
        os.makedirs(os.path.dirname(self.usage_log) or ".", exist_ok=True)
        rec = {"model": self.model, "prompt_hash": self.prompt_hash[:12], "schema": self.use_schema,
               "label": label, "finish": finish, **usage}
        with open(self.usage_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    def classify(self, sentence, use_cache=True):
        path = self._cache_path(sentence)
        if use_cache and os.path.exists(path):
            rec = json.load(open(path, encoding="utf-8"))
            return {"label": rec["label"], "cached": True, "usage": rec["usage"], "attempts": 0}
        total = {"input": 0, "output": 0, "thinking": 0}
        label, finish = None, ""
        for attempt in range(1 + INVALID_RETRIES):
            resp = self._post_with_retries(sentence)
            usage = extract_usage(resp)
            for k in total:
                total[k] += usage[k]
            label = parse_label(extract_text(resp))
            try:
                finish = resp["candidates"][0].get("finishReason", "")
            except (KeyError, IndexError, TypeError, AttributeError):
                finish = ""
            self._log_usage(usage, label, finish)
            if label is not None:
                break
        if label is not None and use_cache:  # invalid results are never cached, so a rerun asks again
            os.makedirs(os.path.dirname(path), exist_ok=True)
            json.dump({"label": label, "usage": total}, open(path, "w", encoding="utf-8"))
        return {"label": label, "cached": False, "usage": total, "attempts": attempt + 1}
