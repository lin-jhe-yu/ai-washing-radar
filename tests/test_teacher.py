"""Tests for src/classify/teacher_sample.py and teacher_label.py. Synthetic data and stub transports only: no network, no key
from the real environment, no waiting. Run from the repo root: python tests/test_teacher.py (or pytest)."""
import io
import json
import os
import random
import sys
import tempfile
import threading
from collections import Counter
from contextlib import redirect_stdout

sys.path.insert(0, "src/classify")
import pandas as pd

import llm_gemini as G
import teacher_label as TL
import teacher_sample as TS

FAKE_KEY = "FAKE-KEY-FOR-TESTS-9876543210"
SMALL = {"Business": 10, "MD&A": 5, "Risk Factors": 10}
VOCAB = [f"w{k}x{k * 7 % 13}" for k in range(300)]


def text(rng, tag):
    return f"{tag} " + " ".join(rng.choice(VOCAB) for _ in range(14))


def fixture(n_ciks=40, filings_per_year=40, per_filing=6, seed=1, sparse=None):
    """Write parse10k/<year>/sentences.parquet, filings.parquet and an evaluation CSV into a temp dir.
    sparse: (section, year) whose sentences are mostly dropped. Returns (dir, planted) with planted texts for the exclusions."""
    rng = random.Random(seed)
    d = tempfile.mkdtemp()
    filings, k = [], 0
    for y in TS.YEARS:
        rows = []
        for f in range(filings_per_year):
            cik = 1000 + rng.randrange(n_ciks)
            acc = f"{cik:010d}-{y % 100:02d}-{f:06d}"
            filings.append({"accession": acc, "cik": cik})
            for _ in range(per_filing):
                sec = rng.choice(TS.SECTIONS)
                if sparse == (sec, y) and rng.random() < 0.97:
                    continue
                k += 1
                rows.append({"accession": acc, "section": sec, "sentence": text(rng, f"s{k}")})
        os.makedirs(os.path.join(d, str(y)))
        pd.DataFrame(rows).to_parquet(os.path.join(d, str(y), "sentences.parquet"), index=False)
    # planted cases, all in 2023 Business of the first filing of that year
    acc = filings[filings_per_year]["accession"]
    eval_texts = [text(rng, f"eval{j}") for j in range(5)]
    planted = {"exact": eval_texts[0], "near": eval_texts[1] + " and more", "dup": text(rng, "dupcopy"), "eval": eval_texts}
    p = os.path.join(d, "2023", "sentences.parquet")
    s = pd.read_parquet(p)
    extra = [{"accession": acc, "section": "Business", "sentence": t} for t in (planted["exact"], planted["near"])]
    extra += [{"accession": a["accession"], "section": "Business", "sentence": planted["dup"]} for a in filings[filings_per_year:filings_per_year + 3]]
    pd.concat([s, pd.DataFrame(extra)], ignore_index=True).to_parquet(p, index=False)
    pd.DataFrame(filings).to_parquet(os.path.join(d, "filings.parquet"), index=False)
    ev = pd.DataFrame({"id": range(21, 21 + len(eval_texts)), "accession": "x", "cik": "1", "company": "c", "year": 2023,
                       "section": "Business", "sentence": eval_texts, "label": "concrete", "notes": ""})
    ev.to_csv(os.path.join(d, "eval.csv"), index=False)
    return d, planted


def make(d, batch, out=None, targets=SMALL, **kw):
    out = out or os.path.join(d, "teacher")
    buf = io.StringIO()
    res = TS.make_batch(batch, root=d, filings=os.path.join(d, "filings.parquet"), eval_path=os.path.join(d, "eval.csv"),
                        out_dir=out, targets=targets, check_eval_size=False, log=lambda m: print(m, file=buf), **kw)
    return res, out, buf.getvalue()


def test_sampling_constraints_and_exclusions():
    d, planted = fixture()
    ids, out, log = make(d, 1)
    assert len(ids) == sum(SMALL.values())
    # per section the total is exact and years are equal (2 per year for Business and Risk Factors, 1 for MD&A)
    tab = pd.crosstab(ids["section"], ids["year"])
    for s, t in SMALL.items():
        assert tab.loc[s].sum() == t and set(tab.loc[s]) == {t // 5}, tab
    assert ids.groupby("accession").size().max() <= 3 and ids.groupby("cik").size().max() <= 15
    sent = TS.load_sentences(d)
    texts = dict(zip(sent["sid"], sent["sentence"]))
    chosen = [texts[s] for s in ids["sid"]]
    assert not set(chosen) & set(planted["eval"]) and planted["near"] not in chosen
    assert len(set(chosen)) == len(chosen)  # no duplicate texts
    assert "exact text of an evaluation sentence: 1" in log and "difflib ratio >= 0.85 to an evaluation sentence: 1" in log
    assert "exact duplicate text (later copies): 2" in log  # three copies planted, the first is kept
    assert "sha256" in log
    for t in chosen[:20]:
        assert t not in log  # no sentence text in the output
    assert list(pd.read_csv(os.path.join(out, "batch1_ids.csv")).columns) == TS.ID_COLUMNS  # ids and metadata only


def test_caps_bind():
    d, _ = fixture(n_ciks=6, filings_per_year=12, per_filing=40)  # 6 companies: the company cap of 15 is hit quickly
    ids, _, log = make(d, 1, targets={"Business": 10, "MD&A": 5, "Risk Factors": 10})
    assert ids.groupby("cik").size().max() <= 15 and ids.groupby("accession").size().max() <= 3
    assert len(ids) <= 6 * 15


def test_determinism():
    d, _ = fixture()
    a, out_a, log_a = make(d, 1, out=os.path.join(d, "a"))
    b, out_b, log_b = make(d, 1, out=os.path.join(d, "b"))
    assert TS.sha256_file(TS.ids_path(1, out_a)) == TS.sha256_file(TS.ids_path(1, out_b))
    assert open(TS.ids_path(1, out_a)).read() == open(TS.ids_path(1, out_b)).read()


def test_batch2_needs_batch1_and_does_not_overlap():
    d, _ = fixture()
    try:
        make(d, 2)
        raise AssertionError("batch 2 without batch 1 must stop")
    except TS.StopRun as e:
        assert "draw batch 1 first" in str(e)
    assert not os.path.exists(os.path.join(d, "teacher", "batch2_ids.csv"))
    b1, out, _ = make(d, 1)
    b2, out, log = make(d, 2)
    assert not set(b1["sid"]) & set(b2["sid"]) and len(b2) == sum(SMALL.values())
    both = pd.concat([b1, b2])
    assert both.groupby("cik").size().max() <= 15 and both.groupby("accession").size().max() <= 3
    assert (b2["batch"] == 2).all() and "batch 1 rows removed from the pool" in log


def test_caps_count_over_both_batches():
    d, _ = fixture(n_ciks=8, filings_per_year=12, per_filing=40)
    b1, out, _ = make(d, 1, targets={"Business": 40, "MD&A": 20, "Risk Factors": 40})
    b2, out, log = make(d, 2, targets={"Business": 40, "MD&A": 20, "Risk Factors": 40})
    both = pd.concat([b1, b2])
    assert both.groupby("cik").size().max() <= 15 and both.groupby("accession").size().max() <= 3
    assert len(both) <= 8 * 15 and "SHORT" in log  # 8 companies x 15 = 120 slots over both batches, 200 asked


def test_sparse_stratum_moves_quota():
    d, _ = fixture(sparse=("Business", 2024), per_filing=12)
    ids, _, log = make(d, 1, targets={"Business": 50, "MD&A": 25, "Risk Factors": 50})
    tab = pd.crosstab(ids["section"], ids["year"])
    assert tab.loc["Business"].sum() == 50 and tab.loc["Business", 2024] < 10
    assert "moved: Business 2024" in log and "moved to" in log
    assert tab.loc["MD&A"].sum() == 25  # the other sections are not affected


def test_refuses_to_overwrite_a_different_draw():
    d, _ = fixture()
    make(d, 1)
    p = os.path.join(d, "teacher", "batch1_ids.csv")
    open(p, "a").write("tamper\n")
    try:
        make(d, 1)
        raise AssertionError("must refuse")
    except TS.StopRun as e:
        assert "differs" in str(e)
    make(d, 1, force=True)  # --force restores it


def test_near_duplicates_equal_brute_force():
    rng = random.Random(5)
    base = [text(rng, f"b{i}") for i in range(12)]
    ev = base[:4]
    cand = []
    for i in range(60):
        t = rng.choice(base)
        k = rng.randrange(0, 40)
        cand.append(t[: max(0, len(t) - k)] + (" extra" * rng.randrange(0, 3)))
    cand += [text(rng, f"c{i}") for i in range(30)]
    fast = TS.near_duplicates(cand, ev, 0.85)
    brute = [any(TS.RL.similarity(c, e) >= 0.85 for e in ev) for c in cand]
    assert list(fast) == brute and sum(brute) > 5


def test_sentence_id_depends_on_all_parts():
    a = TS.sentence_id("a", "Business", "x")
    assert a != TS.sentence_id("b", "Business", "x") and a != TS.sentence_id("a", "MD&A", "x") and a != TS.sentence_id("a", "Business", "y")
    assert a == TS.sentence_id("a", "Business", "x") and len(a) == 16


# ---------------------------------------------------------------- labeler

class Stub:
    """Thread-safe stub transport. label_for(sentence) -> reply text; tokens per call are fixed."""

    def __init__(self, label_for=None, tin=1000, tout=5, think=20):
        self.lock, self.calls, self.seen, self.keys = threading.Lock(), 0, Counter(), set()
        self.label_for = label_for or (lambda s: "vague")
        self.usage = (tin, tout, think)

    def __call__(self, url, body, key):
        s = body["contents"][0]["parts"][0]["text"]
        with self.lock:
            self.calls += 1
            self.seen[s] += 1
            self.keys.add(key)
        tin, tout, think = self.usage
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"label": self.label_for(s)})
                                                       if self.label_for(s) in G.LABELS else self.label_for(s)}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": tin, "candidatesTokenCount": tout, "thoughtsTokenCount": think}}


class Env:
    def __init__(self, key=FAKE_KEY):
        self.key = key

    def __enter__(self):
        self.old = os.environ.get(G.KEY_ENV)
        if self.key is None:
            os.environ.pop(G.KEY_ENV, None)
        else:
            os.environ[G.KEY_ENV] = self.key

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop(G.KEY_ENV, None)
        else:
            os.environ[G.KEY_ENV] = self.old


def labeled(d, out, transport, **kw):
    buf = io.StringIO()
    cache = os.path.join(d, "cache")
    res, stop = TL.run(1, out_dir=out, root=d, cache_dir=cache, transport=transport, sleep=lambda s: None,
                       log=lambda m: print(m, file=buf), today="2026-11-21", **kw)
    return res, stop, buf.getvalue()


def test_dry_run_reads_no_key_and_makes_no_call():
    d, _ = fixture()
    _, out, _ = make(d, 1)
    stub = Stub()
    with Env(None):
        buf = io.StringIO()
        res, stop = TL.run(1, dry_run=True, out_dir=out, root=d, cache_dir=os.path.join(d, "cache"), transport=stub,
                           log=lambda m: print(m, file=buf))
    t = buf.getvalue()
    assert res is None and stub.calls == 0 and "DRY RUN" in t
    assert "25 sentences" in t and "0.02 USD" in t and "0.000714" in t and "cap 3.0 USD" in t
    assert not os.path.exists(TL.labels_path(1, out))


def test_missing_key_stops_before_any_call():
    d, _ = fixture()
    _, out, _ = make(d, 1)
    stub = Stub()
    with Env(None):
        try:
            labeled(d, out, stub)
            raise AssertionError("must stop")
        except TS.StopRun as e:
            assert G.KEY_ENV in str(e) and stub.calls == 0


def test_label_run_output_cache_and_no_key_anywhere():
    d, _ = fixture()
    ids, out, _ = make(d, 1)
    stub = Stub()
    with Env():
        res, stop, log = labeled(d, out, stub, workers=1)
    assert stop is None and len(res) == len(ids) and (res["label"] == "vague").all()
    assert stub.calls == len(ids) and "COMPLETE" in log
    lab = pd.read_parquet(TL.labels_path(1, out))
    assert list(lab.columns) == ["sid", "label", "input_tokens", "output_tokens", "thinking_tokens", "cached", "attempts"]
    assert list(lab["sid"]) == list(ids["sid"]) or set(lab["sid"]) == set(ids["sid"])
    assert (lab["input_tokens"] == 1000).all()
    # the key is in no output, no cache file, not in the log; and the key reached the transport only as the key argument
    assert stub.keys == {FAKE_KEY}
    blob = log.encode()
    for root_, _, files in os.walk(d):
        for f in files:
            if f.endswith(".parquet") and "sentences" in f:
                continue
            blob += open(os.path.join(root_, f), "rb").read()
    assert FAKE_KEY.encode() not in blob
    # sentence texts are not in the terminal output
    sent = TS.load_sentences(d)
    for t in sent["sentence"].head(30):
        assert t not in log
    # a rerun costs nothing
    stub2 = Stub()
    with Env():
        res2, stop2, log2 = labeled(d, out, stub2, workers=1)
    assert stub2.calls == 0 and res2["cached"].all() and "estimated cost of this run: 0.0000 USD" in log2


def test_cost_cap_stops_cleanly_and_keeps_the_cache():
    d, _ = fixture()
    ids, out, _ = make(d, 1)
    stub = Stub(tin=1_000_000, tout=0, think=0)  # 0.30 USD per call at the Flash Lite list price
    with Env():
        res, stop, log = labeled(d, out, stub, workers=1, max_usd=1.0)
    assert stop and "cost cap reached" in stop
    assert stub.calls == 4 and len(res) == 4 and "INCOMPLETE" in log  # 0.9 < 1.0 after three calls, 1.2 after four
    assert len(pd.read_parquet(TL.labels_path(1, out))) == 4
    assert len(os.listdir(os.path.join(d, "cache", G.PRIMARY))) == 4
    stub2 = Stub(tin=1_000_000, tout=0, think=0)
    with Env():
        res2, stop2, log2 = labeled(d, out, stub2, workers=1, max_usd=100.0)
    assert stop2 is None and len(res2) == len(ids) and stub2.calls == len(ids) - 4  # the four finished ones are not asked again


def test_invalid_is_retried_once_then_recorded_not_guessed():
    d, _ = fixture()
    ids, out, _ = make(d, 1)
    sent = TS.load_sentences(d)
    bad = sent[sent["sid"] == ids["sid"].iloc[3]]["sentence"].iloc[0]
    stub = Stub(label_for=lambda s: "I cannot tell" if s == bad else "risk")
    with Env():
        res, stop, log = labeled(d, out, stub, workers=1)
    assert stub.seen[bad] == 2  # asked twice, not more
    row = res[res["sid"] == ids["sid"].iloc[3]].iloc[0]
    assert row["label"] == "invalid" and row["attempts"] == 2
    assert (res["label"] == "invalid").sum() == 1 and "invalid: 1" in log
    # not cached: a rerun asks for the invalid one again
    stub2 = Stub(label_for=lambda s: "concrete")
    with Env():
        res2, _, _ = labeled(d, out, stub2, workers=1)
    assert stub2.calls == 1 and stub2.seen[bad] == 1
    assert res2[res2["sid"] == ids["sid"].iloc[3]].iloc[0]["label"] == "concrete"


def test_concurrency_does_not_duplicate_calls():
    d, _ = fixture()
    ids, out, _ = make(d, 1, targets={"Business": 40, "MD&A": 20, "Risk Factors": 40})
    stub = Stub()
    with Env():
        res, stop, log = labeled(d, out, stub, workers=4)
    assert stop is None and len(res) == len(ids) == 100
    assert stub.calls == 100 and max(stub.seen.values()) == 1 and len(stub.seen) == 100


def test_api_failure_stops_cleanly():
    d, _ = fixture()
    _, out, _ = make(d, 1)

    def boom(url, body, key):
        raise G.ApiError(400, "bad request")

    with Env():
        res, stop, log = labeled(d, out, boom, workers=2)
    assert stop and "API failure" in stop and len(res) == 0


def test_prompt_must_match_the_frozen_hash():
    _, h = G.load_prompt()
    assert h == TL.FROZEN_PROMPT_SHA256


def test_main_rejects_a_fast_pace():
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert TL.main(["--batch", "1", "--workers", "8", "--pace-s", "0.1", "--dry-run"]) == 1
    assert "1,000 requests per minute" in buf.getvalue()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
