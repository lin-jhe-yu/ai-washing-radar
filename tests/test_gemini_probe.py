"""Tests for src/serve/gemini_probe.py: fake transports only, no network, no real key, no file written.
Run from the repo root: python tests/test_gemini_probe.py (or pytest)."""
import json
import os
import re
import sys

sys.path.insert(0, "src/serve")
import gemini_probe as P

KEY = "AIzaSyFAKE-KEY-0123456789abcdefghij"
FC_TURN = {"role": "model", "parts": [{"functionCall": {"name": "count_sentences", "args": {"year": 2026, "section": "Business"}}, "thoughtSignature": "sig"}]}
FIRST = {"candidates": [{"content": FC_TURN, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": 10}}
SECOND = {"candidates": [{"content": {"role": "model", "parts": [{"text": "There are 123 sentences."}]}}],
          "usageMetadata": {"promptTokenCount": 150, "candidatesTokenCount": 8, "thoughtsTokenCount": 0}}


class Fake:
    """transport(url, body, key): answers from a list; a ProbeApiError in the list is raised; every call is recorded."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, url, body, key):
        self.calls.append((url, json.loads(json.dumps(body)), key))
        a = self.answers[min(len(self.calls) - 1, len(self.answers) - 1)]
        if isinstance(a, Exception):
            raise a
        return 200, a


def run(transport, env=None, argv=()):
    lines = []
    code = P.run(list(argv), {"GEMINI_API_KEY": KEY} if env is None else env, transport, lines.append, today="2026-12-02")
    return code, lines


def test_function_call_then_text_prints_everything_asked_for():
    t = Fake([FIRST, SECOND])
    code, lines = run(t)
    text = "\n".join(lines)
    assert code == 0 and len(t.calls) == 2
    assert "call 1: HTTP 200; functionCall: yes" in text
    assert 'name: count_sentences; arguments: {"section": "Business", "year": 2026}' in text
    assert "tokens input 100, output 20, thinking 10" in text and "estimated cost" in text
    assert "call 2: HTTP 200; final text contains the dummy value 123: yes" in text
    # cost = (100 * 0.30 + 30 * 2.50) / 1e6 for call 1 with the lite list price
    assert "0.000105 USD" in text


def test_the_requests_have_the_assumed_fields():
    t = Fake([FIRST, SECOND])
    run(t)
    (url1, b1, k1), (url2, b2, k2) = t.calls
    assert url1 == url2 == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent" and k1 == k2 == KEY
    assert b1["contents"] == [{"role": "user", "parts": [{"text": "How many sentences are in the Business section in 2026? Use the function."}]}]
    decl = b1["tools"][0]["functionDeclarations"][0]
    assert decl["name"] == "count_sentences" and set(decl["parameters"]["properties"]) == {"year", "section"}
    assert decl["parameters"]["properties"]["year"]["type"] == "integer" and decl["parameters"]["properties"]["section"]["type"] == "string"
    assert b1["generationConfig"]["maxOutputTokens"] == 200 and b2["generationConfig"]["maxOutputTokens"] == 200
    assert b2["contents"][1] == FC_TURN                                         # the model turn goes back unchanged
    assert b2["contents"][2] == {"role": "user", "parts": [{"functionResponse": {"name": "count_sentences", "response": {"count": 123}}}]}
    assert set(b1) == {"contents", "tools", "generationConfig"}


def test_a_503_prints_only_the_status_and_the_status_word():
    t = Fake([P.ProbeApiError(503, "UNAVAILABLE")])
    code, lines = run(t)
    assert code == 1 and len(t.calls) == 1 and lines == ["call 1: HTTP 503 UNAVAILABLE"]


def test_the_default_transport_reduces_http_errors_to_status_and_word():
    import io
    import urllib.error
    import urllib.request
    body = json.dumps({"error": {"code": 503, "message": "overloaded " + KEY, "status": "UNAVAILABLE"}}).encode()
    orig = urllib.request.urlopen
    try:
        urllib.request.urlopen = lambda req, timeout=None: (_ for _ in ()).throw(urllib.error.HTTPError("u", 503, "x", {}, io.BytesIO(body)))
        try:
            P.default_transport("https://x", {}, KEY)
        except P.ProbeApiError as e:
            assert (e.status, e.text) == (503, "UNAVAILABLE") and KEY not in str(e) and "overloaded" not in str(e)
        else:
            raise AssertionError("must raise")
        bad = json.dumps({"error": {"status": "lower case <script>"}}).encode()
        urllib.request.urlopen = lambda req, timeout=None: (_ for _ in ()).throw(urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(bad)))
        try:
            P.default_transport("https://x", {}, KEY)
        except P.ProbeApiError as e:
            assert (e.status, e.text) == (400, "UNKNOWN")
        urllib.request.urlopen = lambda req, timeout=None: (_ for _ in ()).throw(urllib.error.URLError("dns " + KEY))
        try:
            P.default_transport("https://x", {}, KEY)
        except P.ProbeApiError as e:
            assert (e.status, e.text) == (0, "NETWORK_ERROR") and KEY not in str(e)
    finally:
        urllib.request.urlopen = orig


def test_the_key_never_appears_in_any_output():
    echo = {"candidates": [{"content": {"role": "model", "parts": [{"text": "key is " + KEY + " and 123"}]}}], "usageMetadata": {}}
    outputs = []
    for answers in ([FIRST, SECOND], [FIRST, echo], [P.ProbeApiError(500, "INTERNAL")], [RuntimeError("boom " + KEY)], [{"candidates": []}]):
        outputs += run(Fake(answers))[1]
    odd = {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": "x " + KEY, "args": {"k": KEY}}}]}}], "usageMetadata": {}}
    outputs += run(Fake([odd, SECOND]))[1]
    text = "\n".join(outputs)
    assert KEY not in text and "AIzaSy" not in text and "<key>" in text


def test_the_missing_key_is_refused_without_a_call():
    t = Fake([FIRST])
    code, lines = run(t, env={})
    assert code == 2 and t.calls == [] and "GEMINI_API_KEY is not set" in lines[0]
    code, lines = run(t, env={"GEMINI_API_KEY": ""})
    assert code == 2 and t.calls == []


def test_a_bad_model_id_is_refused_without_a_call():
    t = Fake([FIRST])
    code, lines = run(t, argv=["--model", "x/../y?key=1"])
    assert code == 2 and t.calls == []


def test_at_most_two_calls_even_if_the_model_keeps_asking_for_the_function():
    t = Fake([FIRST])            # the same functionCall answer every time
    code, lines = run(t)
    assert len(t.calls) == 2 and code == 0
    assert "final text contains the dummy value 123: no" in "\n".join(lines)
    caller = P.Caller(t, "gemini-3.5-flash-lite", KEY)
    caller.post({}), caller.post({})
    try:
        caller.post({})
    except P.StopRun as e:
        assert "hard stop" in str(e)
    else:
        raise AssertionError("a third call must be refused")
    assert len(t.calls) == 4     # the two of the run and the two of this check; the third was never sent


def test_no_function_call_means_no_second_call():
    text_only = {"candidates": [{"content": {"role": "model", "parts": [{"text": "I cannot."}]}}], "usageMetadata": {"promptTokenCount": 5}}
    t = Fake([text_only])
    code, lines = run(t)
    assert code == 1 and len(t.calls) == 1 and "functionCall: no" in "\n".join(lines) and "no second call" in lines[-1]


def test_the_cost_limit_stops_before_the_second_call():
    huge = {"candidates": [{"content": FC_TURN}], "usageMetadata": {"promptTokenCount": 10_000_000, "candidatesTokenCount": 0, "thoughtsTokenCount": 0}}
    t = Fake([huge, SECOND])
    code, lines = run(t)
    assert code == 1 and len(t.calls) == 1 and "passes 0.05 USD" in lines[-1]
    assert P.cost_usd("gemini-3.5-flash-lite", {"input": 1_000_000, "output": 0, "thinking": 0}, "2026-12-02") == 0.30
    assert P.cost_usd("gemini-3.8-flash", {"input": 0, "output": 1_000_000, "thinking": 0}, "2026-12-02") == 3.75
    assert P.cost_usd("gemini-3.8-flash", {"input": 0, "output": 1_000_000, "thinking": 0}, "2027-01-02") == 7.50
    assert P.cost_usd("some-other-model", {"input": 1, "output": 1, "thinking": 1}, "2026-12-02") is None


def test_the_price_table_equals_the_one_in_run_llm_baseline():
    src = open("src/classify/run_llm_baseline.py", encoding="utf-8").read()
    for entry in ('G.MODEL_FLASH: [("2026-12-31", 0.75, 3.75), ("9999-12-31", 1.50, 7.50)]', 'G.MODEL_LITE: [("9999-12-31", 0.30, 2.50)]'):
        assert entry in src, entry
    assert P.PRICES[P.G.MODEL_FLASH] == [("2026-12-31", 0.75, 3.75), ("9999-12-31", 1.50, 7.50)] and P.PRICES[P.G.MODEL_LITE] == [("9999-12-31", 0.30, 2.50)]


def test_the_probe_writes_no_file_and_is_ascii_and_stdlib_only():
    src = open("src/serve/gemini_probe.py", encoding="utf-8").read()
    assert src.isascii()
    assert not re.search(r"(?<![A-Za-z_.])open\(", src) and "makedirs" not in src and ".write(" not in src
    imports = set(re.findall(r"^(?:import|from) ([a-z_.]+)", src, re.M))
    assert imports <= {"argparse", "datetime", "json", "os", "re", "sys", "urllib.error", "urllib.request", "llm_gemini"}, imports
    assert P.MAX_CALLS == 2 and P.MAX_OUTPUT_TOKENS == 200 and P.MAX_COST_USD == 0.05


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
