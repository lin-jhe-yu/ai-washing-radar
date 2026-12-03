"""Gemini function-calling probe: at most two generateContent calls to see whether the model asks for a function and uses its answer.

Run from the repository root:
  python src/serve/gemini_probe.py [--model gemini-3.5-flash-lite]

The key comes only from the environment variable GEMINI_API_KEY; the probe refuses to run without it and never prints, logs or writes it. It writes
no file. Standard library only (urllib).

Call 1: one function declaration, count_sentences(year: integer, section: string), and the user text "How many sentences are in the Business section
in 2026? Use the function." It prints the HTTP status, whether the answer has a functionCall, its name and arguments, the token counts and the
estimated cost. If a functionCall came back, call 2 sends the model's own turn back together with a function response that carries the DUMMY value
{"count": 123} (it is a dummy used only to see whether the model repeats it; it is never shown as data) and prints whether the final text contains 123.
Limits: maxOutputTokens 200, a hard stop after 2 calls, and a stop when the estimated cost passes 0.05 USD. Error output is reduced to the HTTP
status and the error status text (for example UNAVAILABLE); no message text from the server is shown.

Reused from src/classify/llm_gemini.py (standard library only, so it imports without numpy): request_url, KEY_ENV, TIMEOUT_S, TEMPERATURE,
THINKING_LEVEL, extract_usage and the model names. Not reused: http_transport (it keeps the server's message, this probe keeps only the status text)
and the price table, which lives in src/classify/run_llm_baseline.py (not in llm_gemini.py) and is copied below because importing that module needs
numpy and the classifier code; a test compares the numbers with its source text.
"""
import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "classify"))
import llm_gemini as G

MAX_CALLS = 2
MAX_OUTPUT_TOKENS = 200
MAX_COST_USD = 0.05
FUNCTION_NAME = "count_sentences"
USER_TEXT = "How many sentences are in the Business section in 2026? Use the function."
DUMMY_RESULT = {"count": 123}      # a DUMMY: sent back only to see whether the model repeats it; it is not data and is never shown as data
DUMMY_NUMBER = "123"
MODEL_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")      # the model id goes into the URL path
STATUS_TEXT_RE = re.compile(r"[A-Z][A-Z_]{0,39}")
# Paid-tier list prices in USD per 1M tokens, copied from src/classify/run_llm_baseline.py PRICES: (valid through date, input, output).
PRICES = {
    G.MODEL_FLASH: [("2026-12-31", 0.75, 3.75), ("9999-12-31", 1.50, 7.50)],
    G.MODEL_LITE: [("9999-12-31", 0.30, 2.50)],
}


class StopRun(Exception):
    pass


class ProbeApiError(Exception):
    """An HTTP or network failure reduced to a status number and a status word; it never holds the server's message or the key."""

    def __init__(self, status, text):
        super().__init__(f"HTTP {status} {text}")
        self.status, self.text = status, text


def declaration():
    return {"name": FUNCTION_NAME, "description": "Number of AI sentences in one section of the 10-K filings of one filing year.",
            "parameters": {"type": "object",
                           "properties": {"year": {"type": "integer", "description": "Filing year, for example 2026"},
                                          "section": {"type": "string", "description": "Section name, for example Business"}},
                           "required": ["year", "section"]}}


def generation_config(model):
    gen = {"temperature": G.TEMPERATURE, "maxOutputTokens": MAX_OUTPUT_TOKENS}
    if model in G.THINKING_LEVEL:
        gen["thinkingConfig"] = {"thinkingLevel": G.THINKING_LEVEL[model]}
    return gen


def user_turn():
    return {"role": "user", "parts": [{"text": USER_TEXT}]}


def body_call1(model):
    return {"contents": [user_turn()], "tools": [{"functionDeclarations": [declaration()]}], "generationConfig": generation_config(model)}


def body_call2(model, model_turn):
    """model_turn is the content object of the first answer, sent back unchanged (it may carry a thought signature the API requires)."""
    response_turn = {"role": "user", "parts": [{"functionResponse": {"name": FUNCTION_NAME, "response": dict(DUMMY_RESULT)}}]}
    return {"contents": [user_turn(), model_turn, response_turn], "tools": [{"functionDeclarations": [declaration()]}],
            "generationConfig": generation_config(model)}


def default_transport(url, body, key):
    """POST the body; return (HTTP status, parsed JSON). Raises ProbeApiError with the status and the error status word only."""
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=G.TIMEOUT_S) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        word = "UNKNOWN"
        try:
            cand = json.loads(e.read().decode("utf-8", "replace"))["error"]["status"]
            if isinstance(cand, str) and STATUS_TEXT_RE.fullmatch(cand):
                word = cand
        except (ValueError, KeyError, TypeError):
            pass
        raise ProbeApiError(e.code, word) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProbeApiError(0, "NETWORK_ERROR") from None
    except ValueError:
        raise ProbeApiError(0, "BAD_RESPONSE") from None


class Caller:
    """Makes the calls and enforces the hard stop after MAX_CALLS."""

    def __init__(self, transport, model, key):
        self.transport, self.model, self.key, self.calls = transport, model, key, 0

    def post(self, body):
        if self.calls >= MAX_CALLS:
            raise StopRun(f"hard stop: {MAX_CALLS} calls were already made")
        self.calls += 1
        return self.transport(G.request_url(self.model), body, self.key)


def price_for(model, on_date):
    for until, p_in, p_out in PRICES.get(model, []):
        if on_date <= until:
            return p_in, p_out
    return None


def cost_usd(model, usage, on_date):
    """Estimated paid-tier cost with the list prices; thinking tokens are billed as output. None if the model has no recorded price."""
    p = price_for(model, on_date)
    if p is None:
        return None
    return (usage["input"] * p[0] + (usage["output"] + usage["thinking"]) * p[1]) / 1e6


def first_content(resp):
    try:
        c = resp["candidates"][0]["content"]
        return c if isinstance(c, dict) and isinstance(c.get("parts"), list) else None
    except (KeyError, IndexError, TypeError):
        return None


def function_call(resp):
    c = first_content(resp)
    for p in (c or {}).get("parts", []):
        if isinstance(p, dict) and isinstance(p.get("functionCall"), dict):
            return p["functionCall"]
    return None


def final_text(resp):
    c = first_content(resp)
    return "".join(p.get("text", "") for p in (c or {}).get("parts", []) if isinstance(p, dict) and not p.get("thought"))


def describe_usage(usage, cost):
    c = "no list price recorded for this model" if cost is None else f"estimated cost {cost:.6f} USD (list prices, E)"
    return f"tokens input {usage['input']}, output {usage['output']}, thinking {usage['thinking']}; {c}"


def run(argv=None, env=None, transport=default_transport, out=print, today=None):
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(description="Gemini function-calling probe (at most 2 calls).")
    ap.add_argument("--model", default=G.MODEL_LITE)
    args = ap.parse_args(argv)
    key = env.get(G.KEY_ENV, "")
    scrub = lambda t: str(t).replace(key, "<key>") if key else str(t)       # noqa: E731
    say = lambda t: out(scrub(t))                                           # noqa: E731
    if not key:
        say(f"STOP: the environment variable {G.KEY_ENV} is not set; no call was made")
        return 2
    if not MODEL_ID_RE.fullmatch(args.model):
        say("STOP: the model id has characters that are not allowed in a URL path; no call was made")
        return 2
    on_date = today or datetime.date.today().isoformat()
    caller = Caller(transport, args.model, key)
    spent = 0.0
    try:
        status, resp = caller.post(body_call1(args.model))
        usage = G.extract_usage(resp)
        cost = cost_usd(args.model, usage, on_date)
        spent += cost or 0.0
        fc = function_call(resp)
        say(f"call 1: HTTP {status}; functionCall: {'yes' if fc else 'no'}")
        if fc:
            say(f"  name: {fc.get('name')}; arguments: {json.dumps(fc.get('args', {}), sort_keys=True)}")
        say("  " + describe_usage(usage, cost))
        if not fc:
            say("no functionCall came back, so there is no second call")
            return 1
        if spent > MAX_COST_USD:
            say(f"STOP: the estimated cost {spent:.6f} USD passes {MAX_COST_USD} USD; no second call")
            return 1
        status, resp = caller.post(body_call2(args.model, first_content(resp)))
        usage = G.extract_usage(resp)
        cost = cost_usd(args.model, usage, on_date)
        spent += cost or 0.0
        say(f"call 2: HTTP {status}; final text contains the dummy value {DUMMY_NUMBER}: {'yes' if DUMMY_NUMBER in final_text(resp) else 'no'}")
        say("  " + describe_usage(usage, cost))
        say(f"calls made: {caller.calls}; estimated total {spent:.6f} USD")
        return 0
    except ProbeApiError as e:
        say(f"call {caller.calls}: HTTP {e.status} {e.text}")
        return 1
    except StopRun as e:
        say(f"STOP: {e}")
        return 1
    except Exception as e:      # the class only: a message could echo the request
        say(f"STOP: {type(e).__name__} (message not shown)")
        return 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
