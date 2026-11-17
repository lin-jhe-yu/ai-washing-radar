"""Tests for src/classify/llm_gemini.py and run_llm_baseline.py. Fake transport only: no network, no key, no waiting.
Run from the repo root: python tests/test_llm_baseline.py (or pytest)."""
import json
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
import numpy as np

import eval_harness as H
import llm_gemini as G
import run_llm_baseline as RL

FAKE_KEY = "FAKE-KEY-FOR-TESTS-0123456789"
PROMPT, PROMPT_HASH = G.load_prompt()


def resp(text, tin=100, tout=5, think=20, finish="STOP"):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
            "usageMetadata": {"promptTokenCount": tin, "candidatesTokenCount": tout, "thoughtsTokenCount": think}}


class FakeTransport:
    """Returns queued items in order; an Exception item is raised."""

    def __init__(self, items):
        self.items, self.calls, self.bodies = list(items), 0, []

    def __call__(self, url, body, key):
        self.calls += 1
        self.bodies.append((url, body, key))
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make(transport, **kw):
    d = tempfile.mkdtemp()
    sleeps = []
    cl = G.GeminiClassifier(G.PRIMARY, PROMPT, transport=transport, sleep=sleeps.append, cache_dir=os.path.join(d, "c"),
                            usage_log=os.path.join(d, "u.jsonl"), key=FAKE_KEY, **kw)
    return cl, sleeps, d


def test_parse_label():
    assert G.parse_label('{"label": "concrete"}') == "concrete"
    assert G.parse_label('{"label": " Vague "}') == "vague"
    assert G.parse_label("risk") == "risk"
    assert G.parse_label(" Risk.\n") == "risk"
    assert G.parse_label('"vague"') == "vague"
    assert G.parse_label("The label is concrete") == "concrete"
    assert G.parse_label("concrete or vague") is None  # two labels
    assert G.parse_label('{"label": "not_ai"}') is None
    assert G.parse_label('{"label": "unknown"}') is None
    assert G.parse_label('{"answer": "risk"}') is None
    assert G.parse_label("") is None and G.parse_label(None) is None
    assert G.parse_label("concretely") is None  # whole word only


def test_request_body_fields():
    b = G.build_request_body("PROMPT", "A sentence.", G.MODEL_FLASH)
    assert b["systemInstruction"]["parts"][0]["text"] == "PROMPT"
    assert b["contents"] == [{"role": "user", "parts": [{"text": "A sentence."}]}]
    gc = b["generationConfig"]
    assert gc["temperature"] == 0 and gc["thinkingConfig"]["thinkingLevel"] == "low"
    assert gc["responseMimeType"] == "application/json"
    assert gc["responseJsonSchema"]["properties"]["label"]["enum"] == ["concrete", "vague", "risk"]
    assert G.build_request_body("P", "S", G.MODEL_LITE)["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "minimal"
    no = G.build_request_body("P", "S", G.MODEL_FLASH, use_schema=False)["generationConfig"]
    assert "responseMimeType" not in no and "responseJsonSchema" not in no and "responseSchema" not in no
    assert G.request_url(G.MODEL_FLASH) == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    assert G.request_url(G.MODEL_LITE).endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert FAKE_KEY not in json.dumps(b)


def test_cache_prevents_second_call_and_pass_two_bypasses_it():
    t = FakeTransport([resp('{"label": "vague"}'), resp('{"label": "risk"}')])
    cl, _, _ = make(t)
    a = cl.classify("s1")
    b = cl.classify("s1")
    assert t.calls == 1 and a["label"] == "vague" and not a["cached"] and b["cached"] and b["usage"] == a["usage"]
    c = cl.classify("s1", use_cache=False)  # bypass: a real call, result not stored
    assert t.calls == 2 and c["label"] == "risk"
    assert cl.classify("s1")["label"] == "vague"  # the cache still holds the first result


def test_cache_key_depends_on_model_prompt_and_sentence():
    d = tempfile.mkdtemp()
    kw = dict(transport=FakeTransport([]), cache_dir=d, usage_log="", key=FAKE_KEY)
    a = G.GeminiClassifier(G.PRIMARY, "P1", **kw)._cache_path("s")
    assert a != G.GeminiClassifier(G.SECONDARY, "P1", **kw)._cache_path("s")
    assert a != G.GeminiClassifier(G.PRIMARY, "P2", **kw)._cache_path("s")
    assert a != G.GeminiClassifier(G.PRIMARY, "P1", **kw)._cache_path("t")


def test_invalid_output_is_retried_once():
    t = FakeTransport([resp("hmm"), resp('{"label": "risk"}')])
    cl, _, _ = make(t)
    r = cl.classify("s")
    assert r["label"] == "risk" and r["attempts"] == 2 and t.calls == 2
    assert r["usage"]["input"] == 200  # both attempts are counted


def test_invalid_twice_counts_as_none_and_is_not_cached():
    t = FakeTransport([resp("hmm"), resp(""), resp("hmm"), resp("hmm")])
    cl, _, _ = make(t)
    r = cl.classify("s")
    assert r["label"] is None and t.calls == 2
    cl.classify("s")
    assert t.calls == 4  # a rerun asks again because nothing was cached
    assert RL.INVALID not in H.CLASSES  # an invalid output can never equal a true label


def test_retry_limit_and_exponential_backoff_on_429():
    err = G.ApiError(429, "quota")
    t = FakeTransport([err] * 10)
    cl, sleeps, _ = make(t, max_retries=3)
    try:
        cl.classify("s")
    except G.StopRun as e:
        assert "4 attempts" in str(e)
    else:
        raise AssertionError("expected StopRun")
    assert t.calls == 4
    backoffs = [s for s in sleeps if s != cl.pace_s]
    assert backoffs == [2.0, 4.0, 8.0]


def test_recovers_after_5xx():
    t = FakeTransport([G.ApiError(503, "busy"), resp('{"label": "concrete"}')])
    cl, sleeps, _ = make(t)
    assert cl.classify("s")["label"] == "concrete" and t.calls == 2 and 2.0 in sleeps


def test_http_400_is_not_retried_and_message_is_kept():
    t = FakeTransport([G.ApiError(400, "Invalid JSON payload received. Unknown name responseJsonSchema")])
    cl, _, _ = make(t)
    try:
        cl.classify("s")
    except G.ApiError as e:
        assert e.status == 400 and "responseJsonSchema" in str(e) and FAKE_KEY not in str(e)
    else:
        raise AssertionError("expected ApiError")
    assert t.calls == 1


def test_key_is_never_written():
    t = FakeTransport([resp('{"label": "vague"}')])
    cl, _, d = make(t)
    cl.classify("a sentence")
    for root, _, files in os.walk(d):
        for f in files:
            assert FAKE_KEY not in open(os.path.join(root, f), encoding="utf-8").read()
    assert t.bodies[0][2] == FAKE_KEY  # the key reaches only the transport (header), not the body
    assert FAKE_KEY not in json.dumps(t.bodies[0][1])


def test_usage_log_has_one_line_per_call():
    t = FakeTransport([resp("x"), resp('{"label": "risk"}', tin=7, tout=3, think=11)])
    cl, _, d = make(t)
    cl.classify("s")
    lines = [json.loads(l) for l in open(os.path.join(d, "u.jsonl"), encoding="utf-8")]
    assert len(lines) == 2 and lines[1]["input"] == 7 and lines[1]["output"] == 3 and lines[1]["thinking"] == 11
    assert lines[0]["label"] is None and lines[1]["label"] == "risk"


def test_missing_key_stops_before_any_call():
    cl = G.GeminiClassifier(G.PRIMARY, "P", transport=FakeTransport([]), sleep=lambda s: None, cache_dir=tempfile.mkdtemp(),
                            usage_log="", key="")
    old = os.environ.pop(G.KEY_ENV, None)
    try:
        cl.classify("s")
    except G.StopRun:
        pass
    else:
        raise AssertionError("expected StopRun")
    finally:
        if old is not None:
            os.environ[G.KEY_ENV] = old


def test_pacing_between_calls():
    t = FakeTransport([resp('{"label": "vague"}')] * 2)
    cl, sleeps, _ = make(t, )
    cl.pace_s = 6.0
    cl.classify("a")
    cl.classify("b")
    assert sleeps == [6.0]  # no pause before the first call, one pause before the second


def test_cost_arithmetic():
    u = {"input": 1_000_000, "output": 1_000_000, "thinking": 0}
    assert abs(RL.cost_usd(G.MODEL_FLASH, u, "2026-12-31") - (0.75 + 3.75)) < 1e-9
    assert abs(RL.cost_usd(G.MODEL_FLASH, u, "2027-01-01") - (1.50 + 7.50)) < 1e-9
    assert abs(RL.cost_usd(G.MODEL_LITE, u, "2026-11-16") - (0.30 + 2.50)) < 1e-9
    think = {"input": 0, "output": 500_000, "thinking": 500_000}  # thinking is billed as output
    assert abs(RL.cost_usd(G.MODEL_FLASH, think, "2026-12-31") - 3.75) < 1e-9


def test_decision_rule_boundaries():
    assert RL.decide(70.8) == "IMPROVED"
    assert RL.decide(70.79) == "NOT IMPROVED"
    assert RL.decide(100.0) == "IMPROVED"
    assert RL.decide(67.8) == "NOT IMPROVED"
    assert RL.LLM_MIN_MACRO_F1 == 70.8


def test_prompt_examples_come_from_dev_ids_only():
    rows = H.load_all_rows()
    ids = RL.prompt_example_ids(rows)
    assert len(ids) == 6 and max(ids) <= 20
    for i in ids:
        r = rows[rows["id"] == i].iloc[0]
        assert f"Sentence: {r['sentence']}\nLabel: {r['label']}" in PROMPT
    df, _ = H.load_eval_data()
    assert len(df) == 234
    for s in df["sentence"]:
        assert s not in PROMPT  # no evaluation sentence is in the prompt


LONG = ("These developments may increase our compliance burden and costs in connection with use of AI and lead to legal "
        "liability if we fail to comply with new and evolving laws, regulations and guidance on automated decision making "
        "that apply to our products and to the vendors we rely on in several jurisdictions.")


def test_near_duplicate_ai_versus_artificial_intelligence():
    variant = LONG.replace("use of AI", "use of artificial intelligence")
    assert LONG != variant and RL.similarity(LONG, variant) >= RL.NEAR_DUP_RATIO
    assert RL.has_near_duplicate(LONG, [variant, "something else entirely"])
    assert not RL.has_near_duplicate(LONG, ["We launched a named product in 2024 and sold it to 40 customers."])
    prompt = "intro\n\n## Examples\n\nSentence: " + LONG + "\nLabel: risk\n"
    res = RL.check_prompt_leak(prompt, [variant, "unrelated sentence"])
    assert res["ratio"] == 1 and res["whole"] == 0 and res["hits"][0][1] == 0


def test_check_prompt_leak_counts_whole_prefix_and_ratio():
    prompt = "Sentence: " + LONG + "\nLabel: risk\n"
    assert RL.check_prompt_leak(prompt, [LONG])["whole"] == 1
    same_start = LONG[:70] + " and then a completely different ending about something unrelated to the first part."
    r = RL.check_prompt_leak(prompt, [same_start])
    assert r["prefix"] == 1 and r["whole"] == 0 and r["ratio"] == 0
    assert RL.check_prompt_leak(prompt, ["nothing in common here"]) ["hits"] == []


def test_frozen_prompt_has_zero_hits_against_the_evaluation_set():
    df, _ = H.load_eval_data()
    res = RL.check_prompt_leak(PROMPT, list(df["sentence"]))
    assert res["examples"] == 6 and res["evaluated"] == 234
    assert res["whole"] == 0 and res["prefix"] == 0 and res["ratio"] == 0 and res["hits"] == []


def test_example_rule_skips_near_duplicates():
    rows = H.load_all_rows()
    df, _ = H.load_eval_data()
    ev = list(df["sentence"])
    old_example = rows[rows["id"] == 5].iloc[0]["sentence"]
    assert RL.has_near_duplicate(old_example, ev)  # dev id 5 is a near-duplicate of evaluation id 230
    ids = RL.prompt_example_ids(rows, ev)
    assert ids == [1, 2, 3, 4, 6, 7] and 5 not in ids
    for i in ids:
        assert not RL.has_near_duplicate(rows[rows["id"] == i].iloc[0]["sentence"], ev)
    assert not set(RL.dev_sentences(rows)["id"]) & set(ids)


def test_dev_sentences_exclude_prompt_examples_and_eval_rows():
    rows = H.load_all_rows()
    dev = RL.dev_sentences(rows)
    assert dev["id"].max() <= 20 and not set(dev["id"]) & set(RL.prompt_example_ids(rows))
    df, _ = H.load_eval_data()
    assert not set(dev["id"]) & set(df["id"])


def test_prompt_has_no_han_and_is_hashed():
    assert not any(0x4E00 <= ord(ch) <= 0x9FFF for ch in PROMPT)
    assert len(PROMPT_HASH) == 64


def test_invalid_counts_as_wrong_and_substitution_for_bootstrap():
    y = ["concrete", "vague", "risk"]
    p = ["concrete", RL.INVALID, "risk"]
    m = H.metrics(y, p, H.CLASSES)
    assert abs(m["accuracy"] - 2 / 3) < 1e-9
    sub = RL.substitute_invalid(y, p, H.CLASSES)
    assert list(sub) == ["concrete", "risk", "risk"] and sub[1] != y[1]


def test_report_builds_from_fake_predictions_without_network():
    df, _ = H.load_eval_data()
    truth = list(df["label"])
    preds = {G.PRIMARY: truth, G.SECONDARY: [RL.INVALID] * len(truth)}
    usage = {m: {"input": 10, "output": 2, "thinking": 3} for m in preds}
    b_row = {k: 0.5 for k in RL.RB.metric_rows(H.CLASSES)}
    rep = RL.build_report(df, preds, usage, PROMPT_HASH, {"schema": True}, b_row)
    assert "LLM DECISION: IMPROVED" in rep and "Bias check by label provenance" in rep and PROMPT_HASH in rep
    preds[G.PRIMARY] = [RL.INVALID] * len(truth)
    assert "LLM DECISION: NOT IMPROVED" in RL.build_report(df, preds, usage, PROMPT_HASH, {"schema": False}, b_row)


def test_sensitivity_excludes_exposed_ids():
    df, _ = H.load_eval_data()
    assert RL.EXPOSED_IDS == [44, 46, 147, 230] and set(RL.EXPOSED_IDS) <= set(df["id"])
    truth = list(df["label"])
    wrong = [("vague" if t != "vague" else "risk") if i in RL.EXPOSED_IDS else t for i, t in zip(df["id"], truth)]
    sens = RL.sensitivity_rows(df, {"perfect_outside": wrong, "all_truth": truth})
    assert sens["perfect_outside"]["n"] == 230 and sens["perfect_outside"]["accuracy"] == 1.0  # exposed rows are not scored
    assert sens["all_truth"]["n"] == 230
    rep = RL.build_report(df, {G.PRIMARY: truth}, {G.PRIMARY: {"input": 1, "output": 1, "thinking": 1}}, PROMPT_HASH, {"schema": True},
                          {k: 0.5 for k in RL.RB.metric_rows(H.CLASSES)}, {"accuracy": 0.7, "macro_f1": 0.6})
    assert "Sensitivity: excluding exposed ids (report only" in rep and "[44, 46, 147, 230]" in rep and "n = 230" in rep


def test_frozen_prompt_no_longer_contains_the_exposed_wording():
    for text in ("IoT, 5G and AI are driving", "synthesize data sets", "New AI laws may raise compliance costs",
                 "We currently use AI solutions, and AI may become important"):
        assert text not in PROMPT
    assert "Generic data-analysis purposes" in PROMPT


def _report_for(models, noisy=False):
    df, _ = H.load_eval_data()
    truth = list(df["label"])
    preds = {m: ([RL.INVALID if i % 7 == 0 else x for i, x in enumerate(truth)] if noisy else truth) for m in models}
    usage = {m: {"input": 10, "output": 2, "thinking": 3} for m in models}
    b_row = {k: 0.5 for k in RL.RB.metric_rows(H.CLASSES)}
    return RL.build_report(df, preds, usage, PROMPT_HASH, {"schema": True}, b_row, {"accuracy": 0.7, "macro_f1": 0.6})


def test_report_secondary_only_gives_no_verdict():
    for noisy in (False, True):
        rep = _report_for([G.SECONDARY], noisy)
        assert "LLM DECISION: not evaluated (primary model gemini-3.5-flash-lite not run)" in rep
        assert "LLM DECISION: IMPROVED" not in rep and "LLM DECISION: NOT IMPROVED" not in rep
        assert RL.POST_HOC_NOTE not in rep  # the post-hoc note belongs to a verdict only
        assert "Models run for this report: gemini-3.8-flash" in rep
        assert "| gemini-3.8-flash |" in rep and "| gemini-3.5-flash-lite |" not in rep  # tables hold the secondary only
        for block in ("Hard question", "Sensitivity: excluding exposed ids", "Bias check by label provenance", "Tokens and equivalent cost"):
            assert block in rep


def test_report_primary_only_has_a_verdict_and_no_secondary_rows():
    rep = _report_for([G.PRIMARY])
    assert "LLM DECISION: IMPROVED" in rep and "Models run for this report: gemini-3.5-flash-lite" in rep
    assert "| gemini-3.8-flash |" not in rep
    assert _report_for([G.PRIMARY], noisy=True).count("LLM DECISION:") == 1


def test_report_both_models_unchanged_in_structure():
    rep = _report_for([G.PRIMARY, G.SECONDARY])
    assert "Models run for this report" not in rep  # the extra line appears only for single-model runs
    assert "| gemini-3.8-flash |" in rep and "| gemini-3.5-flash-lite |" in rep
    assert rep.count("LLM DECISION:") == 1 and "LLM DECISION: IMPROVED" in rep
    sec = _report_for([G.PRIMARY, G.SECONDARY], noisy=True)  # the verdict follows the primary model only
    assert sec.count("LLM DECISION:") == 1


def test_primary_is_flash_lite_and_the_post_hoc_note_follows_the_verdict():
    assert G.PRIMARY == "gemini-3.5-flash-lite" and G.SECONDARY == "gemini-3.8-flash"
    assert G.THINKING_LEVEL[G.PRIMARY] == "minimal" and G.THINKING_LEVEL[G.SECONDARY] == "low"
    assert RL.MODELS == {"primary": G.MODEL_LITE, "secondary": G.MODEL_FLASH}
    for models in ([G.PRIMARY], [G.PRIMARY, G.SECONDARY]):
        lines = _report_for(models).split("\n")
        k = next(i for i, l in enumerate(lines) if l.startswith("LLM DECISION: "))
        assert lines[k + 1] == RL.POST_HOC_NOTE  # the note is on the line directly below the verdict
    for noisy in (False, True):
        rep = _report_for([G.PRIMARY], noisy)
        assert "replaced for availability" in rep and "post-hoc" in rep  # settings section and verdict note
    assert RL.LLM_MIN_MACRO_F1 == 70.8 and RL.EXPOSED_IDS == [44, 46, 147, 230]


def test_complete_cache_needs_no_key_and_no_network():
    d = tempfile.mkdtemp()
    sents = ["first sentence", "second sentence"]
    fill = G.GeminiClassifier(G.PRIMARY, PROMPT, transport=FakeTransport([resp('{"label": "vague"}'), resp('{"label": "risk"}')]),
                              sleep=lambda s: None, cache_dir=d, usage_log="", key=FAKE_KEY)
    first = [fill.classify(s)["label"] for s in sents]
    boom = FakeTransport([])  # any call raises IndexError: a network call would be a failure
    old = os.environ.pop(G.KEY_ENV, None)
    try:
        cl = G.GeminiClassifier(G.PRIMARY, PROMPT, transport=boom, sleep=lambda s: None, cache_dir=d, usage_log="", key=None)
        again = [cl.classify(s) for s in sents]
        assert [r["label"] for r in again] == first and all(r["cached"] for r in again)
        assert boom.calls == 0 and cl.calls == 0
        try:
            cl.classify("a sentence that is not cached")
        except G.StopRun as e:
            assert G.KEY_ENV in str(e) and boom.calls == 0  # missing key stops before any call
        else:
            raise AssertionError("expected StopRun")
    finally:
        if old is not None:
            os.environ[G.KEY_ENV] = old


def test_provenance_groups_cover_all_rows():
    df, _ = H.load_eval_data()
    rows = RL.provenance_table(df, {"m": list(df["label"])})
    assert sum(r[1] for r in rows) == len(df)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
