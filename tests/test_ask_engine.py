"""Tests for app/ask_engine.py: fake Gemini transports, a fake MCP session, temporary ledger and saved-example files, fake process tables.
No network, no real key, no mcp package, no real server. Run from the repo root: python tests/test_ask_engine.py (or pytest)."""
import asyncio
import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
from types import SimpleNamespace as NS

sys.path.insert(0, "app")
import ask_engine as E
import ask_verify as V
import fact_cards as FC

# Fakes built at run time from pieces, so that no literal connection string, key or id stays in this file.
SECRET = "".join(["mongodb", "+srv", "://", "probeuser", ":", "Sup3rSecretPw", chr(64), "cluster-zz9.abcd123.mongo", "db.net", "/?retryWrites=true"])
KEY = "".join(["AIza", "SyFAKE", "-KEY-", "0123456789", "abcdefghij"])
CID = "".join(["conn", "-", "7f3a", "9c21", "-", "b4e5", "-", "d00d"])
PROMPT_SHA256 = "4e857f96756dd18de5669c88d3346de071a3360ec42edc006f2b441bc163cd39"
ACC = "0000320193-26-000001"


def tmp():
    return tempfile.mkdtemp()


def result(text, is_error=False):
    return NS(content=[NS(text=text)], is_error=is_error, structured_content=None)


# ------------------------------------------------------------------------------------------------------------------ validation

def test_every_function_accepts_good_arguments():
    good = {"count_sentences": [{}, {"year": 2026}, {"year": 2026.0, "section": "MD&A", "final_label": "vague", "label_source": "teacher", "word": " generative "}],
            "group_sentences": [{"by": "year"}, {"by": "section", "year": 2025, "label_source": "student"}],
            "distinct_sentences": [{"field": "accession"}, {"field": "cik", "section": "Business"}],
            "example_sentences": [{"word": "agentic"}, {"word": "agentic", "year": 2024, "section": "Risk Factors", "final_label": "risk", "limit": 2}],
            "count_company_years": [{}, {"filing_year": 2023, "main_population": True}],
            "company_year_stats": [{"stat": "p0"}, {"stat": "share_n_equals_1", "filing_year": 2022, "main_population": False}]}
    for name, cases in good.items():
        for args in cases:
            clean, err = E.validate(name, args)
            assert err is None and isinstance(clean, dict), (name, args, err)
    assert E.validate("count_sentences", {"word": "  x  ", "year": 2026.0})[0] == {"word": "x", "year": 2026}
    assert E.validate("example_sentences", {"word": "x", "limit": 99})[0]["limit"] == 3                         # capped
    assert E.validate("count_sentences", {"year": None, "word": "   "})[0] == {}                                 # nulls and blanks are not given


def test_every_function_rejects_bad_arguments_with_an_error_text():
    bad = [("count_sentences", {"year": 2021}), ("count_sentences", {"year": 2027}), ("count_sentences", {"year": "2026"}), ("count_sentences", {"year": True}),
           ("count_sentences", {"year": 2026.5}), ("count_sentences", {"section": "Item 1"}), ("count_sentences", {"final_label": "bad"}),
           ("count_sentences", {"label_source": "claude"}), ("count_sentences", {"word": "w" * 61}), ("count_sentences", {"word": 5}),
           ("count_sentences", {"cik": 1}), ("count_sentences", [1]), ("group_sentences", {}), ("group_sentences", {"by": "cik"}),
           ("group_sentences", {"by": "text"}), ("distinct_sentences", {"field": "text"}), ("distinct_sentences", {}),
           ("example_sentences", {}), ("example_sentences", {"word": "   "}), ("example_sentences", {"word": "x", "limit": 0}),
           ("example_sentences", {"word": "x", "label_source": "student"}), ("count_company_years", {"main_population": "yes"}),
           ("count_company_years", {"filing_year": 1999}), ("count_company_years", {"year": 2026}), ("company_year_stats", {}),
           ("company_year_stats", {"stat": "median"}), ("company_year_stats", {"stat": "p0", "filing_year": 2030}),
           ("rank_companies", {}), ("count_sentences; drop", {})]
    for name, args in bad:
        clean, err = E.validate(name, args)
        assert clean is None and isinstance(err, str) and err, (name, args)
    assert E.validate("count_sentences", {"w" * 100: 1})[1].startswith("unknown argument") and len(E.validate("count_sentences", {"w" * 100: 1})[1]) < 80


def test_a_failed_validation_makes_no_mcp_call():
    calls, steps = [], []
    text = E.execute("count_sentences", {"year": 1999}, lambda t, a: calls.append((t, a)), steps)
    assert calls == [] and text.startswith("error: year") and steps[0]["error"] and steps[0]["mcp_tool"] is None
    assert E.execute("nope", {}, lambda t, a: calls.append(1), steps) == "error: unknown function" and calls == []


# ------------------------------------------------------------------------------------------------------------------ pipelines

def test_the_pipelines_for_each_function():
    s = {"database": "aiwr", "collection": "sentences"}
    cy = {"database": "aiwr", "collection": "company_year"}
    search = {"$search": {"index": "text_idx", "text": {"query": "generative", "path": "text"}}}
    assert E.build_call("count_sentences", {}) == ("count", {**s, "query": {}})
    assert E.build_call("count_sentences", {"year": 2026, "section": "Business"}) == ("count", {**s, "query": {"year": 2026, "section": "Business"}})
    assert E.build_call("count_sentences", {"word": "generative"}) == ("aggregate", {**s, "pipeline": [search, {"$count": "n"}]})
    assert E.build_call("count_sentences", {"word": "generative", "year": 2026, "label_source": "teacher"}) == (
        "aggregate", {**s, "pipeline": [search, {"$match": {"year": 2026, "label_source": "teacher"}}, {"$count": "n"}]})
    assert E.build_call("group_sentences", {"by": "year"}) == ("aggregate", {**s, "pipeline": [{"$group": {"_id": "$year", "n": {"$sum": 1}}}, {"$sort": {"_id": 1}}]})
    assert E.build_call("group_sentences", {"by": "final_label", "section": "MD&A"})[1]["pipeline"] == [
        {"$match": {"section": "MD&A"}}, {"$group": {"_id": "$final_label", "n": {"$sum": 1}}}, {"$sort": {"_id": 1}}]
    assert E.build_call("distinct_sentences", {"field": "accession", "year": 2025})[1]["pipeline"] == [
        {"$match": {"year": 2025}}, {"$group": {"_id": "$accession"}}, {"$count": "n"}]
    assert E.build_call("distinct_sentences", {"field": "cik"})[1]["pipeline"] == [{"$group": {"_id": "$cik"}}, {"$count": "n"}]
    proj = {"_id": 0, "accession": 1, "year": 1, "section": 1, "final_label": 1}
    assert E.build_call("example_sentences", {"word": "generative", "limit": 3, "final_label": "concrete"})[1]["pipeline"] == [
        search, {"$match": {"final_label": "concrete"}}, {"$limit": 3}, {"$project": proj}]
    assert E.build_call("example_sentences", {"word": "generative"})[1]["pipeline"][-2] == {"$limit": 3}
    assert E.build_call("count_company_years", {}) == ("count", {**cy, "query": {}})
    assert E.build_call("count_company_years", {"filing_year": 2024, "main_population": True}) == ("count", {**cy, "query": {"filing_year": 2024, "main_population": True}})
    p0 = E.build_call("company_year_stats", {"stat": "p0", "main_population": True})[1]["pipeline"]
    assert p0[0] == {"$match": {"main_population": True}} and p0[1]["$group"] == {"_id": None, "c": {"$sum": "$c"}, "n": {"$sum": "$n"}} and "p0" in p0[2]["$project"]
    share = E.build_call("company_year_stats", {"stat": "share_n_equals_1"})[1]["pipeline"]
    assert share[0] == {"$match": {"main_population": True}} and "share" in share[2]["$project"]      # the default is the main population
    allp = E.build_call("company_year_stats", {"stat": "p0", "main_population": False})[1]["pipeline"]
    assert "$match" not in allp[0] and "$group" in allp[0]      # false means no filter: all company-year documents
    assert E.build_call("count_company_years", {"main_population": False}) == ("count", {**cy, "query": {}})
    for name, args in (("count_sentences", {"word": "x"}), ("group_sentences", {"by": "year"}), ("example_sentences", {"word": "x"}), ("company_year_stats", {"stat": "p0"})):
        text = json.dumps(E.build_call(name, args))
        assert "cik" not in text and "company" not in text.replace("company_year", "") and "connectionId" not in text
    assert [d["name"] for d in E.declarations()] == list(E.SPECS)


# ------------------------------------------------------------------------------------------------------------------ result shaping

def test_result_shaping_keeps_only_allowed_keys_and_values():
    messy = [{"_id": 2023, "n": 5, "cik": 12345, "text": "FULL TEXT", "company_name": "Some Co", "sid": "abc", "label_source": "x"},
             {"_id": "Business", "n": {"$numberInt": "7"}}, {"_id": "Some Company Inc", "n": 1}, {"_id": None, "n": 2}, {"_id": 1999, "n": 3},
             {"accession": ACC, "year": 2026, "section": "MD&A", "final_label": "vague", "snippet": "s" * 500, "text": "SENTENCE TEXT", "cik": 1},
             {"accession": "not an accession", "year": 2019, "section": "Item 7", "final_label": "other"}]
    out = json.loads(E.shape_result("aggregate", result("Found 7 documents <untrusted-user-data-1> " + json.dumps(messy) + " </untrusted-user-data-1> " + SECRET)))
    rows = out["rows"]
    assert rows[0] == {"_id": 2023, "n": 5} and rows[1] == {"_id": "Business", "n": 7}
    assert rows[2] == {"n": 1} and rows[3] == {"n": 2} and rows[4] == {"n": 3}                        # ids that are not years or enumeration values are dropped
    assert rows[5]["accession"] == ACC and rows[5]["year"] == 2026 and "snippet" not in rows[5] and "text" not in rows[5] and "cik" not in rows[5]
    assert len(rows) == 6                                                                                   # the last doc keeps no allowed key
    text = json.dumps(out)
    for forbidden in ("FULL TEXT", "Some Co", "12345", "cik", "company_name", "sid", "label_source", "mongo" + "db"):
        assert forbidden not in text, forbidden


def test_result_shaping_reads_the_count_tool_text_and_caps_rows_and_characters():
    assert json.loads(E.shape_result("count", result('Found 18470 documents in the collection "sentences"'))) == {"rows": [{"count": 18470}]}
    assert json.loads(E.shape_result("count", result("Found 18,470 documents")))["rows"] == [{"count": 18470}]
    assert E.shape_result("aggregate", result("nothing to parse")) == "result not shown"
    assert E.shape_result("aggregate", result('[{"cik": 1, "text": "x"}]')) == "result not shown"
    many = json.dumps([{"_id": 2022, "n": i} for i in range(100)])
    assert len(json.loads(E.shape_result("aggregate", result(many)))["rows"]) == 20
    big = json.dumps([{"accession": ACC, "year": 2026, "section": "Business", "final_label": "risk", "snippet": "z" * 300} for _ in range(20)])
    shaped = E.shape_result("aggregate", result(big))
    assert len(shaped) <= 4000 and len(json.loads(shaped)["rows"]) == 20 and "snippet" not in shaped and "zzz" not in shaped
    assert E.shape_result("aggregate", NS(content=[], structured_content=[{"n": 9}], is_error=False)) == '{"rows":[{"n":9}]}'


# ------------------------------------------------------------------------------------------------------------------ Gemini loop

def usage(i=100, o=20):
    return {"promptTokenCount": i, "candidatesTokenCount": o, "thoughtsTokenCount": 0}


def fc_resp(*calls):
    parts = [{"functionCall": {"name": n, "args": a}, "thoughtSignature": "sig"} for n, a in calls]
    return {"candidates": [{"content": {"role": "model", "parts": parts}}], "usageMetadata": usage()}


def text_resp(t):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": t}]}}], "usageMetadata": usage()}


class Transport:
    """Answers from a list (the last one repeats); an Exception in the list is raised; every body is recorded as JSON."""

    def __init__(self, answers):
        self.answers, self.bodies, self.keys = list(answers), [], []

    def __call__(self, url, body, key):
        self.bodies.append(json.loads(json.dumps(body)))
        self.keys.append(key)
        a = self.answers[min(len(self.bodies) - 1, len(self.answers) - 1)]
        if isinstance(a, Exception):
            raise a
        return 200, a


def fresh_budget(spent=0.0, total=0.0):
    ledger = E.Ledger(os.path.join(tmp(), "ledger.json"))
    if total:
        ledger.add(total)
    return E.Budget(ledger, spent)


class Clock:
    def __init__(self, step=0.0):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def test_a_function_call_then_text_with_a_fake_mcp_call():
    mcp_calls = []

    def mcp(tool, arguments):
        mcp_calls.append((tool, arguments))
        return result('Found 18470 documents in the collection "sentences"')
    t = Transport([fc_resp(("count_sentences", {"year": 2026, "section": "Business"})), text_resp("There are 18470 sentences.")])
    b = fresh_budget()
    r = E.answer_question("How many sentences are in the Business section in 2026?", KEY, mcp, b, transport=t, sleep=lambda s: None, today="2026-12-02")
    assert r["state"] == "ok" and r["text"] == "There are 18470 sentences." and r["rounds"] == 1 and len(t.bodies) == 2
    assert mcp_calls == [("count", {"database": "aiwr", "collection": "sentences", "query": {"year": 2026, "section": "Business"}})]
    step = r["steps"][0]
    assert step["function"] == "count_sentences" and step["mcp_tool"] == "count" and step["arguments"] == {"year": 2026, "section": "Business"} and step["elapsed"] is not None
    assert "result" not in json.dumps(step) and "18470" not in json.dumps(step)                       # steps never hold results
    first, second = t.bodies
    assert first["generationConfig"]["maxOutputTokens"] == 600 and first["generationConfig"]["temperature"] == 0 and "thinkingConfig" in first["generationConfig"]
    assert first["systemInstruction"]["parts"][0]["text"] == E.SYSTEM_PROMPT and first["tools"][0]["functionDeclarations"] == E.declarations()
    assert second["contents"][1]["parts"][0]["thoughtSignature"] == "sig"                              # the model turn goes back unchanged
    assert second["contents"][2] == {"role": "user", "parts": [{"functionResponse": {"name": "count_sentences", "response": {"result": '{"rows":[{"count":18470}]}'}}}]}
    assert t.keys == [KEY, KEY]
    expect = (100 * 0.30 + 20 * 2.50) / 1e6 * 2
    assert abs(r["cost"] - expect) < 1e-12 and abs(b.session_spent - expect) < 1e-12 and abs(b.ledger.total() - expect) < 1e-9


def test_several_rounds_and_several_calls_in_one_round():
    t = Transport([fc_resp(("group_sentences", {"by": "year"}), ("count_company_years", {"main_population": True})),
                   fc_resp(("distinct_sentences", {"field": "accession"})), text_resp("done")])
    seen = []
    r = E.answer_question("q", KEY, lambda tool, a: seen.append(tool) or result('[{"n": 1}]'), fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["state"] == "ok" and r["rounds"] == 2 and seen == ["aggregate", "count", "aggregate"] and len(r["steps"]) == 3
    assert len(t.bodies[1]["contents"][2]["parts"]) == 2                                                # both answers in one user turn


def test_the_round_cap_stops_after_six_rounds():
    t = Transport([fc_resp(("count_sentences", {}))])
    r = E.answer_question("q", KEY, lambda tool, a: result("Found 1 documents"), fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["state"] == "round_cap" and r["rounds"] == 6 and len(t.bodies) == 7 and len(r["steps"]) == 6


def test_a_503_is_retried_at_most_twice_with_pauses_of_2_and_5_seconds():
    sleeps = []
    t = Transport([GP_ERR(503), GP_ERR(503), text_resp("ok")])
    r = E.answer_question("q", KEY, None, fresh_budget(), transport=t, sleep=sleeps.append)
    assert r["state"] == "ok" and sleeps == [2, 5] and len(t.bodies) == 3
    sleeps.clear()
    t = Transport([GP_ERR(503)])
    r = E.answer_question("q", KEY, None, fresh_budget(), transport=t, sleep=sleeps.append)
    assert r["state"] == "api_error" and r["detail"] == "503 UNAVAILABLE" and sleeps == [2, 5] and len(t.bodies) == 3
    sleeps.clear()
    t = Transport([GP_ERR(429, "RESOURCE_EXHAUSTED")])
    r = E.answer_question("q", KEY, None, fresh_budget(), transport=t, sleep=sleeps.append)
    assert r["state"] == "api_error" and sleeps == [] and len(t.bodies) == 1                           # only a 503 is retried


def GP_ERR(status, word="UNAVAILABLE"):
    return E.GP.ProbeApiError(status, word)


def test_the_time_limit_per_question():
    t = Transport([fc_resp(("count_sentences", {}))])
    r = E.answer_question("q", KEY, lambda tool, a: result("Found 1 documents"), fresh_budget(), transport=t, sleep=lambda s: None, clock=Clock(step=25.0))
    assert r["state"] == "timeout" and "time limit" in r["text"]
    t = Transport([GP_ERR(503)])
    r = E.answer_question("q", KEY, None, fresh_budget(), transport=t, sleep=lambda s: None, clock=Clock(step=40.0))
    assert r["state"] == "timeout"


def test_an_mcp_failure_and_an_error_result_give_the_model_a_plain_failure_text():
    def boom(tool, a):
        raise RuntimeError("could not reach " + SECRET)
    t = Transport([fc_resp(("count_sentences", {})), text_resp("sorry")])
    r = E.answer_question("q", KEY, boom, fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["text"] == "sorry" and r["steps"][0]["error"] == "RuntimeError"
    assert "error: the database call failed" in json.dumps(t.bodies[1]) and "Sup3rSecretPw" not in json.dumps(t.bodies) + json.dumps(r)
    t = Transport([fc_resp(("count_sentences", {})), text_resp("sorry")])
    r = E.answer_question("q", KEY, lambda tool, a: result("denied " + SECRET, is_error=True), fresh_budget(), transport=t, sleep=lambda s: None)
    assert "error: the database call failed" in json.dumps(t.bodies[1]) and "Sup3rSecretPw" not in json.dumps(t.bodies)


# ------------------------------------------------------------------------------------------------------------------ MCP session

class FakeSession:
    def __init__(self, results, delay=0.0):
        self.results, self.delay, self.calls = results, delay, []
        lc = NS(name="list-connections", description="x", input_schema={"type": "object", "properties": {}})
        self.tools = [NS(name=n, description="uses " + SECRET, input_schema={"type": "object", "properties": {}}) for n in ("count", "aggregate")] + [lc]

    async def list_tools(self):
        return NS(tools=self.tools)

    async def call_tool(self, name, arguments=None):
        self.calls.append((name, dict(arguments or {})))
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.results[name]


def fake_cm(session, launchers):
    @contextlib.asynccontextmanager
    async def cm(launcher):
        launchers.append(launcher)
        yield session
    return cm


def make_bridge(results=None, delay=0.0, procs=lambda: []):
    results = results or {"list-connections": result(json.dumps([{"id": CID, "state": "connected"}])), "count": result("Found 18470 documents"),
                          "aggregate": result('[{"n": 18470}]')}
    session, launchers = FakeSession(results, delay), []
    return E.McpBridge("/x/launcher", session_cm=fake_cm(session, launchers), procs=procs), session, launchers


def test_count_and_aggregate_receive_the_connection_id_and_the_id_never_reaches_the_model_or_the_output():
    bridge, session, launchers = make_bridge()
    bridge.start()
    try:
        t = Transport([fc_resp(("count_sentences", {"year": 2026}), ("group_sentences", {"by": "year"})), text_resp("18470")])
        r = E.answer_question("q", KEY, bridge.call, fresh_budget(), transport=t, sleep=lambda s: None)
        assert launchers == ["/x/launcher"] and r["state"] == "ok"
        assert [c[0] for c in session.calls] == ["list-connections", "count", "aggregate"]
        assert session.calls[0][1] == {} and session.calls[1][1]["connectionId"] == CID and session.calls[2][1]["connectionId"] == CID
        everything = json.dumps(t.bodies) + json.dumps(r) + repr(r)
        assert CID not in everything and "Sup3rSecretPw" not in everything
    finally:
        assert bridge.close() == []


def test_the_bridge_refuses_other_tools_and_closed_sessions_with_safe_messages():
    bridge, session, _ = make_bridge()
    bridge.start()
    for tool in ("connect", "insert-many", "list-connections", "find"):
        try:
            bridge.call(tool, {})
        except E.BridgeError as e:
            assert str(e) == "this tool is not allowed"
        else:
            raise AssertionError(tool)
    assert [c[0] for c in session.calls] == ["list-connections"]
    bridge.close()
    try:
        bridge.call("count", {})
    except E.BridgeError as e:
        assert "not open" in str(e)
    else:
        raise AssertionError("closed")


def test_the_bridge_start_fails_with_a_safe_message_without_one_connection():
    for listing in (result("[]"), result(json.dumps([{"id": CID}, {"id": CID + "x"}]))):
        bridge, session, _ = make_bridge({"list-connections": listing})
        try:
            bridge.start()
        except E.BridgeError as e:
            assert str(e) == "no single database connection could be obtained" and CID not in str(e)
        else:
            raise AssertionError("must fail")
        assert [c[0] for c in session.calls] == ["list-connections"]

    @contextlib.asynccontextmanager
    async def broken(launcher):
        raise ValueError("secret " + SECRET)
        yield
    b = E.McpBridge("/x", session_cm=broken, procs=lambda: [])
    try:
        b.start()
    except E.BridgeError as e:
        assert str(e) == "ValueError" and "Sup3rSecretPw" not in str(e)


def test_a_slow_database_call_times_out_and_close_reports_only_new_child_processes():
    bridge, session, _ = make_bridge(delay=2.0)
    bridge.start()
    try:
        bridge.call("count", {"database": "aiwr", "collection": "sentences", "query": {}}, timeout=0.05)
    except E.BridgeError as e:
        assert str(e) == "the database call timed out"
    else:
        raise AssertionError("must time out")
    me = os.getpid()
    bridge.procs = lambda: [(1, 0), (me, 1), (500, me), (501, 500), (700, 1)]
    assert bridge.close() == [500, 501]                       # children of this process only; the unrelated pid 700 is never listed
    assert bridge.close() == [500, 501] and bridge not in E.BRIDGES
    clean, _, _ = make_bridge()
    clean.start()
    clean.procs = lambda: [(1, 0), (me, 1)]
    assert clean.close() == [] and E.close_all() == []


# ------------------------------------------------------------------------------------------------------------------ spending caps

def test_the_ledger_is_owner_only_accumulates_and_a_damaged_file_counts_as_the_cap():
    path = os.path.join(tmp(), "sub", "ask_spend.json")
    ledger = E.Ledger(path)
    assert ledger.total() == 0.0 and not os.path.exists(path)
    ledger.add(0.01)
    ledger.add(0.02)
    assert abs(E.Ledger(path).total() - 0.03) < 1e-9
    assert (os.stat(path).st_mode & 0o777) == 0o600 and (os.stat(os.path.dirname(path)).st_mode & 0o777) == 0o700 and not os.path.exists(path + ".tmp")
    open(path, "w").write("not json")
    assert E.Ledger(path).total() == E.TOTAL_CAP_USD


def test_the_session_cap_and_the_cumulative_cap_stop_the_calls():
    t = Transport([text_resp("x")])
    r = E.answer_question("q", KEY, None, fresh_budget(spent=0.50), transport=t, sleep=lambda s: None)
    assert r["state"] == "cap" and r["detail"] == "session" and t.bodies == []
    r = E.answer_question("q", KEY, None, fresh_budget(total=2.50), transport=t, sleep=lambda s: None)
    assert r["state"] == "cap" and r["detail"] == "total" and t.bodies == []
    b = fresh_budget(spent=0.49999)
    r = E.answer_question("q", KEY, None, b, transport=Transport([fc_resp(("count_sentences", {})), text_resp("x")]), sleep=lambda s: None,
                          )
    assert b.blocked() == "session" and r["state"] in ("cap", "ok")


def test_the_not_enabled_states_name_only_what_is_missing():
    ok = dict(mcp_available=lambda: True, launcher_exists=lambda p: True)
    s = E.status(env={}, mcp_available=lambda: False, launcher_exists=lambda p: False)
    assert s["enabled"] is False and s["reason"] == ("Not enabled: missing the environment variable GEMINI_API_KEY, the Python package mcp, the launcher file. "
                                                      "The rest of the dashboard works without it.")
    assert "the launcher file" not in E.status(env={}, **ok)["reason"] and "GEMINI_API_KEY" not in E.status(env={"GEMINI_API_KEY": KEY}, mcp_available=lambda: False, launcher_exists=lambda p: True)["reason"]
    ledger = E.Ledger(os.path.join(tmp(), "l.json"))
    assert E.status(env={"GEMINI_API_KEY": KEY}, ledger=ledger, **ok) == {"enabled": True, "reason": ""}
    s = E.status(env={"GEMINI_API_KEY": KEY}, session_cost=0.50, ledger=ledger, **ok)
    assert not s["enabled"] and "per-session spending cap of 0.50 USD" in s["reason"] and s["reason"].endswith("The rest of the dashboard works without it.")
    ledger.add(2.50)
    s = E.status(env={"GEMINI_API_KEY": KEY}, ledger=ledger, **ok)
    assert not s["enabled"] and "cumulative spending cap of 2.50 USD" in s["reason"]
    for env_value in ({}, {"GEMINI_API_KEY": KEY}):
        assert KEY not in E.status(env=env_value, mcp_available=lambda: False, launcher_exists=lambda p: False)["reason"]
    launched = []
    E.status(env={"AIWR_MCP_LAUNCHER": "/some/where"}, mcp_available=lambda: True, launcher_exists=lambda p: launched.append(p) or True)
    assert launched == ["/some/where"]


# ------------------------------------------------------------------------------------------------------------------ saved examples

def test_saved_examples_are_used_only_after_an_api_failure_and_the_file_is_never_created():
    d = tmp()
    path = os.path.join(d, "ask_saved_examples.json")
    q = "How many sentences are in the Business section in 2026?"
    fail = Transport([GP_ERR(503)])
    r = E.answer_with_fallback(q, KEY, None, fresh_budget(), saved_path=path, transport=fail, sleep=lambda s: None)
    assert r["state"] == "api_error" and r["text"] == "The API did not answer." and not os.path.exists(path)
    json.dump([{"question": q, "answer": "Saved: 18470.", "tool_calls": ["count_sentences"]}, {"question": "other", "answer": "x"}], open(path, "w"))
    r = E.answer_with_fallback("  how many sentences are in the  Business section in 2026? ", KEY, None, fresh_budget(), saved_path=path, transport=fail, sleep=lambda s: None)
    assert r["saved"] is True and r["text"] == "Saved: 18470." and r["steps"][0]["function"] == "count_sentences" and r["state"] == "saved"
    r = E.answer_with_fallback("a question without a saved answer", KEY, None, fresh_budget(), saved_path=path, transport=fail, sleep=lambda s: None)
    assert r["saved"] is False and r["state"] == "api_error"
    ok = Transport([text_resp("live answer")])
    r = E.answer_with_fallback(q, KEY, None, fresh_budget(), saved_path=path, transport=ok, sleep=lambda s: None)
    assert r["text"] == "live answer" and r["saved"] is False                                           # a live answer is never replaced
    open(path, "w").write("damaged")
    assert E.load_saved_example(q, path) is None
    assert E.SAVED_BANNER == "The API did not answer. This is a saved example, not a new answer."
    assert not os.path.exists(E.SAVED_EXAMPLES) or isinstance(json.load(open(E.SAVED_EXAMPLES)), list)


# ------------------------------------------------------------------------------------------------------------------ prompt and output

def test_the_system_prompt_has_the_rules_the_project_text_and_a_stable_hash():
    p = E.SYSTEM_PROMPT
    proj = open("docs/qa/project_instructions.txt", encoding="utf-8").read()
    assert p.startswith(proj) and p.isascii()
    for rule in ("Answer only from the function results", "no 8-K data, no Item 4.02 data and no company names", "Never name, rank or list companies", "You never see sentence text.",
                 "Context cards: when cards are given and the question or action is about them, use only the cards and the function results, name the status and the limits of a card when you explain it, and never add a cause that a card does not state. If a question is not about the selected cards, ignore the cards and do not mention them. Never combine cards into a new conclusion. Never name, rank or list companies.",
                 "Write plain text only: no LaTeX and no dollar signs; write p0 as p0.",
                 "Insight answers have four labeled sections; the interpretation is one hedged sentence marked as not measured and never states a cause.",
                 "State the population and the filters that a number covers (for example the main population or all 10-Ks). Quote numbers as returned in the result, which are already rounded.",
                 "never say that any company misleads, lies or washes", "not whether it is true", "Quote numbers exactly as returned",
                 "Answer in the language of the question", "Keep answers short", "You cannot write database queries"):
        assert rule in p, rule
    assert open("docs/qa/ask_system_prompt.txt", encoding="utf-8", newline="").read() == p
    assert hashlib.sha256(p.encode("utf-8")).hexdigest() == PROMPT_SHA256


def test_no_output_contains_the_connection_string_the_host_the_key_or_the_id():
    bridge, session, _ = make_bridge()
    bridge.start()
    outputs = []
    try:
        for answers in ([fc_resp(("count_sentences", {"word": "ai"}), ("example_sentences", {"word": "ai"})), text_resp("fine")],
                        [fc_resp(("count_sentences", {"year": 1999})), text_resp("bad year")], [GP_ERR(500, "INTERNAL")]):
            t = Transport(answers)
            r = E.answer_question("q " + KEY[:4], KEY, bridge.call, fresh_budget(), transport=t, sleep=lambda s: None)
            outputs += [json.dumps(t.bodies[1:]), json.dumps(r)]
    finally:
        bridge.close()
    outputs.append(E.status(env={"GEMINI_API_KEY": KEY}, mcp_available=lambda: False, launcher_exists=lambda p: False)["reason"])
    text = "\n".join(outputs)
    assert "mongodb+srv" not in text and ("mongo" + "db.net") not in text and "Sup3rSecretPw" not in text and KEY not in text and CID not in text


def test_the_engine_has_no_streamlit_import_no_print_and_imports_mcp_lazily():
    src = open("app/ask_engine.py", encoding="utf-8").read()
    assert src.isascii() and "import streamlit" not in src and not re.search(r"(?<![A-Za-z_.])print\(", src)
    assert not re.search(r"^(import mcp$|from mcp import)", src, re.M) and src.count("from mcp import") == 1                  # inside real_session_cm only
    assert src.count("os.environ") == 3 and "connectionId" in src


def test_the_model_never_receives_sentence_text_or_a_snippet():
    row = {"accession": ACC, "year": 2026, "section": "Business", "final_label": "concrete", "snippet": "Acme Corp launched a generative product.",
           "text": "FULL SENTENCE ACME", "cik": 5}
    t = Transport([fc_resp(("example_sentences", {"word": "generative", "limit": 3})), text_resp("Reference only.")])
    seen = []
    r = E.answer_question("Quote me example sentences", KEY, lambda tool, a: seen.append(a) or result(json.dumps([row, row])), fresh_budget(), transport=t, sleep=lambda s: None)
    sent = json.dumps(t.bodies)
    assert r["state"] == "ok" and "Acme" not in sent and "FULL SENTENCE" not in sent and "snippet" not in json.dumps(t.bodies[1]["contents"])
    assert json.loads(t.bodies[1]["contents"][2]["parts"][0]["functionResponse"]["response"]["result"])["rows"][0] == {
        "accession": ACC, "year": 2026, "section": "Business", "final_label": "concrete"}
    pipe = seen[0]["pipeline"]
    assert pipe[-1] == {"$project": {"_id": 0, "accession": 1, "year": 1, "section": 1, "final_label": 1}} and "$text" not in json.dumps(pipe)
    assert "snippet" not in json.dumps(E.declarations()) and "Example sentences are not shown here; the Sentences page shows the text for an accession." in json.dumps(E.declarations())
    assert "snippet" not in E.SYSTEM_PROMPT.lower()


def run_stat(name, args, payload, count_text=None):
    """Run one company-year function through answer_question with a fake MCP call; returns (mcp calls, the result text the model received)."""
    calls = []

    def mcp(tool, arguments):
        calls.append((tool, arguments))
        return result(count_text if tool == "count" else json.dumps(payload))
    t = Transport([fc_resp((name, args)), text_resp("ok")])
    r = E.answer_question("q", KEY, mcp, fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["state"] == "ok"
    return calls, t.bodies[1]["contents"][2]["parts"][0]["functionResponse"]["response"]["result"]


def test_p0_defaults_to_the_main_population_and_the_result_states_the_population():
    full = 4094 / 7214                                     # the fake database returns the unrounded value from the sums 4094 and 7214
    calls, text = run_stat("company_year_stats", {"stat": "p0", "filing_year": 2024}, [{"p0": full}])
    assert calls[0][1]["pipeline"][0] == {"$match": {"filing_year": 2024, "main_population": True}}
    assert json.loads(text) == {"rows": [{"p0": 0.5675, "population": "main population"}]}
    calls, text = run_stat("company_year_stats", {"stat": "p0", "filing_year": 2024, "main_population": False}, [{"p0": 0.5396201074443592}])
    assert calls[0][1]["pipeline"][0] == {"$match": {"filing_year": 2024}}
    assert json.loads(text) == {"rows": [{"p0": 0.5396, "population": "all company-year documents"}]}
    calls, text = run_stat("company_year_stats", {"stat": "share_n_equals_1"}, [{"share": 41.6666666666}])
    assert calls[0][1]["pipeline"][0] == {"$match": {"main_population": True}}
    assert json.loads(text) == {"rows": [{"share": 41.7, "population": "main population"}]}
    calls, text = run_stat("count_company_years", {"filing_year": 2024}, [], count_text="Found 7214 documents")
    assert calls[0][1]["query"] == {"filing_year": 2024} and json.loads(text) == {"rows": [{"count": 7214, "population": "all company-year documents"}]}
    calls, text = run_stat("count_company_years", {"main_population": True}, [], count_text="Found 3622 documents")
    assert calls[0][1]["query"] == {"main_population": True} and json.loads(text) == {"rows": [{"count": 3622, "population": "main population"}]}


def test_rounding_keeps_integers_and_the_sentence_functions_carry_no_population():
    shaped = json.loads(E.shape_result("aggregate", result('[{"p0": 0.56749999, "n": 12, "share": 7.0, "count": 5}]')))
    assert shaped["rows"] == [{"n": 12, "count": 5, "p0": 0.5675, "share": 7.0}] and "16" not in json.dumps(shaped)
    assert json.loads(E.shape_result("aggregate", result('[{"p0": {"$numberDouble": "0.5396201074443592"}}]'), "main population"))["rows"] == [
        {"p0": 0.5396, "population": "main population"}]
    calls, text = run_stat("count_sentences", {"year": 2026}, [], count_text="Found 18470 documents")
    assert json.loads(text) == {"rows": [{"count": 18470}]}
    assert "main_population is false" in json.dumps(E.declarations()) and "state the population" in json.dumps(E.declarations()).lower()
    assert E.shape_result("aggregate", result('[{"population": "invented"}]')) == "result not shown"


# ------------------------------------------------------------------------------------------------------------------ context cards

CARDS = {c["id"]: c for c in FC.load_cards()["cards"]}
GOOD = ("**Observation:** The concrete share falls from 57.0% to 48.4% in Business and MD&A.\n"
        "**Interpretation (not measured):** A reader might see fewer concrete claims, which the cards do not explain.\n"
        "**What it does not show:** The cause is not separated: real change, classifier bias or sampling.\n"
        "**Next look:** Trends")


def test_context_message_for_each_action_and_a_free_question():
    cards = [CARDS["rho"], CARDS["p0_2024"]]
    views = json.dumps([FC.model_view(c) for c in cards], indent=1, ensure_ascii=True)
    for action in ("explain", "limits", "insight"):
        m = E.context_message(cards, action)
        assert m.startswith("Selected cards (JSON):\n" + views) and m.endswith("Instruction: " + E.INSTRUCTIONS[action])
        for hidden in ("recipe", "expect", "source_check", "\"short\"", "\"v\""):
            assert hidden not in m
    assert E.INSTRUCTIONS["explain"] == "Explain what each card means in one or two sentences, using only its fields."
    assert E.INSTRUCTIONS["limits"] == "List the limits recorded on each card and add no others."
    assert "exactly four labeled sections" in E.INSTRUCTIONS["insight"] and "Next look: name one dashboard page" in E.INSTRUCTIONS["insight"]
    q = E.context_message(cards, None, "What does this mean?")
    assert q.startswith(E.FREE_HEAD + ":\n" + views) and q.endswith("Question: What does this mean?")
    assert E.FREE_HEAD == "Context cards (use them only if the question is about them; otherwise ignore them and do not mention them)" and "Instruction" not in q
    try:
        E.context_message(cards, "verify")
    except ValueError:
        pass
    else:
        raise AssertionError("verify has no model message")


def test_explain_limits_and_insight_send_no_functions_and_the_free_question_keeps_them():
    for action in ("explain", "limits", "insight"):
        t = Transport([text_resp(GOOD)])
        r = E.context_answer(action, [CARDS["concrete_share"]], KEY, fresh_budget(), transport=t, sleep=lambda s: None)
        assert r["state"] == "ok" and len(t.bodies) == 1 and "tools" not in t.bodies[0] and "functionDeclarations" not in json.dumps(t.bodies[0])
        assert t.bodies[0]["generationConfig"]["maxOutputTokens"] == 600 and t.bodies[0]["generationConfig"]["temperature"] == 0
        assert t.bodies[0]["systemInstruction"]["parts"][0]["text"] == E.SYSTEM_PROMPT
        assert ("insights" in r) == (action == "insight")
    t = Transport([fc_resp(("count_sentences", {})), text_resp("done")])
    r = E.context_answer(None, [CARDS["rho"]], KEY, fresh_budget(), transport=t, sleep=lambda s: None, question="How many?", mcp_call=lambda tool, a: result("Found 3 documents"))
    assert r["state"] == "ok" and "tools" in t.bodies[0] and t.bodies[0]["contents"][0]["parts"][0]["text"].startswith(E.FREE_HEAD)
    assert r["text"] == "done" and "insights" not in r
    b = fresh_budget(spent=0.5)
    r = E.context_answer("explain", [CARDS["rho"]], KEY, b, transport=Transport([text_resp("x")]), sleep=lambda s: None)
    assert r["state"] == "cap"
    for bad in ([], [CARDS["rho"]] * 2, list(CARDS.values())[:7]):
        t = Transport([text_resp("x")])
        assert E.context_answer("explain", bad, KEY, fresh_budget(), transport=t)["state"] == "invalid_selection" and t.bodies == []


def share_runner(counts):
    """A fake run_function: group_sentences by final_label per (year, section) from a dict; everything else is an error text."""
    def run(name, args):
        assert name == "group_sentences" and args["by"] == "final_label"
        c = counts[(args["year"], args["section"])]
        return json.dumps({"rows": [{"_id": k, "n": v} for k, v in c.items()]})
    return run


def test_verify_card_match_differs_no_recipe_and_error():
    card = dict(CARDS["p0_2024"])
    m = V.verify_card(card, lambda n, a: '{"rows":[{"p0":0.5675,"population":"main population"}]}')
    assert m["status"] == "match" and m["recomputed"] == 0.5675 and m["shown"] == "0.5675" and m["id"] == "p0_2024"
    assert m["calls"][0]["fn"] == "company_year_stats" and m["calls"][0]["args"] == card["recipe"]["args"] and isinstance(m["calls"][0]["seconds"], float)
    assert V.verify_card(card, lambda n, a: '{"rows":[{"p0":0.56749}]}')["status"] == "match"          # equal after rounding to 4 decimals
    d = V.verify_card(card, lambda n, a: '{"rows":[{"p0":0.5396}]}')
    assert d["status"] == "differs" and d["recomputed"] == 0.5396
    assert V.verify_card(CARDS["sentences_total"], lambda n, a: '{"rows":[{"count":145414}]}')["status"] == "match"
    assert V.verify_card(CARDS["sentences_total"], lambda n, a: '{"rows":[{"count":145413}]}')["status"] == "differs"
    n = V.verify_card(CARDS["rho"], lambda n, a: 1 / 0)
    assert n == {"id": "rho", "status": "no_recipe", "shown": "0.087", "recomputed": None, "calls": []}

    def boom(name, args):
        raise RuntimeError("could not reach " + SECRET + " " + CID)
    e = V.verify_card(card, boom)
    assert e["status"] == "error" and e["error"] == "RuntimeError" and e["recomputed"] is None
    assert "Sup3rSecretPw" not in json.dumps(e) and CID not in json.dumps(e)
    assert V.verify_card(card, lambda n, a: "error: the database call failed")["status"] == "error"


def test_the_share_recipe_computed_from_fake_group_counts_gives_57_0_and_48_4():
    counts = {(2022, "Business"): {"concrete": 2000, "vague": 1500, "risk": 100}, (2022, "MD&A"): {"concrete": 1724, "vague": 1306, "risk": 81},
              (2026, "Business"): {"concrete": 6000, "vague": 6500, "risk": 10}, (2026, "MD&A"): {"concrete": 3940, "vague": 4083, "risk": 5}}
    r = V.verify_card(CARDS["concrete_share"], share_runner(counts))
    assert r["status"] == "match" and r["recomputed"] == [57.0, 48.4] and len(r["calls"]) == 4
    assert {(c["args"]["year"], c["args"]["section"]) for c in r["calls"]} == set(counts)
    counts[(2026, "MD&A")] = {"concrete": 1, "vague": 1}
    assert V.verify_card(CARDS["concrete_share"], share_runner(counts))["status"] == "differs"


def test_verify_through_the_real_dispatch_with_a_fake_mcp_call_and_no_leaks():
    seen = []

    def mcp(tool, arguments):
        seen.append((tool, arguments))
        return result('Found 145414 documents in the collection "sentences" ' + SECRET)
    r = V.verify_card(CARDS["sentences_total"], E.make_runner(mcp))
    assert r["status"] == "match" and seen == [("count", {"database": "aiwr", "collection": "sentences", "query": {}})]
    r2 = V.verify_card(CARDS["p0_2024"], E.make_runner(lambda t, a: result('[{"p0": 0.5674906}]')))
    assert r2["status"] == "match" and r2["recomputed"] == 0.5675
    text = json.dumps([r, r2]) + repr([r, r2])
    for bad in ("Sup3rSecretPw", "mongodb+srv", CID, KEY, "sentence text", "FULL TEXT"):
        assert bad not in text


def test_guard_passes_a_good_text_unchanged_and_never_edits_it():
    g = E.guard_insight(GOOD, [CARDS["concrete_share"]])
    assert g["status"] == "ok" and g["warnings"] == [] and g["next_look"] == "Trends"
    assert g["observation"] == "The concrete share falls from 57.0% to 48.4% in Business and MD&A."
    assert g["interpretation"] == "A reader might see fewer concrete claims, which the cards do not explain."
    assert g["limits"] == "The cause is not separated: real change, classifier bias or sampling."
    plain = "Observation: 57% then 48.4%.\nInterpretation (not measured): Possibly fewer concrete claims.\nWhat it does not show: x.\nNext look: Trends."
    assert E.guard_insight(plain, [CARDS["concrete_share"]])["observation"] == "57% then 48.4%."
    assert "Observation" in E.insight_text(g) and E.insight_text(g).count("\n\n") == 3


def test_guard_tolerates_marks_and_colon_places():
    variants = ["# Observation:\n57.0%\n## Interpretation (not measured)\nMaybe.\n- **What it does not show**: none\n* **Next look**: Data",
                "**Observation**: 57.0%\n**Interpretation (not measured)**: Maybe.\n**What it does not show**: none\n**Next look**: Data"]
    for v in variants:
        g = E.guard_insight(v, [CARDS["concrete_share"]])
        assert g["status"] == "ok" and g["observation"] == "57.0%" and g["interpretation"] == "Maybe." and g["next_look"] == "Data", v


def test_guard_missing_section_is_invalid_and_keeps_the_raw_text():
    raw = "Observation: 57.0%.\nInterpretation (not measured): Maybe.\nNext look: Trends"
    g = E.guard_insight(raw, [CARDS["concrete_share"]])
    assert g["status"] == "invalid" and g["raw"] == raw and g["warnings"]


def test_guard_numbers():
    c = [CARDS["concrete_share"]]

    def obs(text):
        return E.guard_insight(GOOD.replace("The concrete share falls from 57.0% to 48.4% in Business and MD&A.", text), c)
    bad = obs("The share falls from 57.0% to 41.2%.")
    assert bad["observation"] == E.WITHHELD_OBSERVATION and bad["warnings"] and bad["status"] == "ok"
    assert obs("The share is 57% in 2022 and 48.4% in 2026.")["observation"] == "The share is 57% in 2022 and 48.4% in 2026."     # 57% against 57.0%
    assert obs("A 10-K and many 10-Ks show 57.0%.")["warnings"] == []                                                          # "10-K" is not a number
    assert obs("A fixed panel of 654 companies shows 59.1% to 52.5%.")["warnings"] == []
    assert obs("The count is 3,622.")["observation"] == E.WITHHELD_OBSERVATION
    assert E.guard_insight(GOOD.replace("57.0% to 48.4%", "3,622"), [CARDS["main_population"]] + c)["warnings"] == []
    assert E.numbers_in("10-K 10-Ks 3,622 and 0.5675 and 57%") == {3622.0, 0.5675, 57.0}


def make_word_test(word):
    def test(word=word):
        text = GOOD.replace("A reader might see fewer concrete claims, which the cards do not explain.", f"Readers may think the share {word} the pattern.")
        g = E.guard_insight(text, [CARDS["concrete_share"]])
        assert g["interpretation"] == E.WITHHELD_INTERPRETATION and g["warnings"], word
        up = E.guard_insight(text.replace(word, word.upper()), [CARDS["concrete_share"]])
        assert up["interpretation"] == E.WITHHELD_INTERPRETATION, word
    return test


for _w in E.FORBIDDEN_WORDS:
    globals()["test_guard_forbidden_word_" + _w.replace(" ", "_")] = make_word_test(_w)


def test_guard_forbidden_words_are_whole_words_only():
    for ok in ("The willingness of readers varies.", "A seller is not mentioned.", "Investment is not discussed."):
        g = E.guard_insight(GOOD.replace("A reader might see fewer concrete claims, which the cards do not explain.", ok), [CARDS["concrete_share"]])
        assert g["interpretation"] == ok, ok


def test_guard_two_sentences_warn_without_an_edit_and_page_names():
    two = "A reader might see fewer concrete claims. The cards do not explain it."
    g = E.guard_insight(GOOD.replace("A reader might see fewer concrete claims, which the cards do not explain.", two), [CARDS["concrete_share"]])
    assert g["interpretation"] == two and any("more than one sentence" in w for w in g["warnings"])
    for name in ("Overview", "Data", "Trends", "The gap", "Sentences", "Evidence"):
        assert E.guard_insight(GOOD.replace("Trends", name), [CARDS["concrete_share"]])["next_look"] == name, name
    assert E.guard_insight(GOOD.replace("Trends", "Dashboard"), [CARDS["concrete_share"]])["next_look"] == "none"
    assert E.guard_insight(GOOD.replace("Trends", "Evidence."), [CARDS["concrete_share"]])["next_look"] == "Evidence."
    for gone in ("Home", "The test", "Q&A"):                                    # names of the old pages are no longer valid
        assert E.guard_insight(GOOD.replace("Trends", gone), [CARDS["concrete_share"]])["next_look"] == "none", gone
    assert E.guard_insight(GOOD.replace("Trends", "**The gap**."), [CARDS["concrete_share"]])["warnings"] == []


def test_insight_end_to_end_with_a_fake_transport_withholds_a_bad_number():
    bad = GOOD.replace("48.4%", "49.9%")
    t = Transport([text_resp(bad)])
    r = E.context_answer("insight", [CARDS["concrete_share"]], KEY, fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["insights"][0]["insight"]["observation"] == E.WITHHELD_OBSERVATION and r["insights"][0]["text"] == bad
    assert "recipe" not in json.dumps(t.bodies) and "source_check" not in json.dumps(t.bodies) and "functionDeclarations" not in json.dumps(t.bodies)


def recording(texts):
    t = Transport([text_resp(x) for x in texts])
    return t


def user_texts(t):
    return [b["contents"][0]["parts"][0]["text"] for b in t.bodies]


def test_insight_makes_one_call_per_card_with_only_that_card_in_the_message():
    cards = [CARDS["concrete_share"], CARDS["rho"], CARDS["p0_2024"]]
    t = recording([GOOD, GOOD, GOOD])
    r = E.context_answer("insight", cards, KEY, fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["state"] == "ok" and len(t.bodies) == 3 and [i["id"] for i in r["insights"]] == [c["id"] for c in cards]
    for c, msg in zip(cards, user_texts(t)):
        assert msg == E.context_message([c], "insight")
        for other in cards:
            if other is not c:
                assert json.dumps(FC.model_view(other), indent=1, ensure_ascii=True) not in msg
    assert all("tools" not in b for b in t.bodies)
    assert all("Base every section on this one card only." in m for m in user_texts(t))


def test_more_than_three_cards_make_no_insight_call():
    t = recording([GOOD] * 4)
    r = E.context_answer("insight", list(CARDS.values())[:4], KEY, fresh_budget(), transport=t, sleep=lambda s: None)
    assert r["state"] == "too_many_cards" and r["text"] == "Insight takes up to 3 cards" and t.bodies == [] and "insights" not in r


def test_the_guard_is_applied_to_each_card_on_its_own():
    bad = GOOD.replace("48.4%", "49.9%")
    t = recording([GOOD, bad])
    r = E.context_answer("insight", [CARDS["concrete_share"], CARDS["rho"]], KEY, fresh_budget(), transport=t, sleep=lambda s: None)
    assert [i["insight"]["status"] for i in r["insights"]] == ["ok", "ok"]
    assert r["insights"][1]["insight"]["observation"] == E.WITHHELD_OBSERVATION and r["insights"][0]["insight"]["observation"] != E.WITHHELD_OBSERVATION


FALLBACK = "Observation: The card states 0.087.\nInterpretation (not measured): The card states the number above and no more.\nWhat it does not show: The limits on the card.\nNext look: The gap"


def test_the_exact_fallback_sentence_passes_the_guard_without_warnings():
    g = E.guard_insight(FALLBACK, [CARDS["rho"]])
    assert g["status"] == "ok" and g["interpretation"] == "The card states the number above and no more." and g["warnings"] == []
    assert "Interpretation (not measured): The card states the number above and no more." in E.INSTRUCTIONS["insight"]
    assert "Do not infer variation, trends or comparisons that the card does not state." in E.INSTRUCTIONS["insight"]


def test_a_failed_card_call_keeps_the_state_and_has_no_guarded_insight():
    t = Transport([text_resp(GOOD)])
    r = E.context_answer("insight", [CARDS["concrete_share"], CARDS["rho"]], KEY, fresh_budget(spent=0.5), transport=t, sleep=lambda s: None)
    assert r["state"] == "cap" and all(i["insight"] is None for i in r["insights"]) and t.bodies == []


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
