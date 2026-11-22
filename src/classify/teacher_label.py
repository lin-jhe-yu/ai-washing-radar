"""Teacher labels for the sampled sentences: Gemini 3.5 Flash Lite, the frozen prompt, one run per sentence.

Run from the repository root (commands in docs/RUNBOOK.md):
  python src/classify/teacher_label.py --batch 1 --dry-run     # plan and estimated cost; does not read the key
  python src/classify/teacher_label.py --batch 1               # the real run (needs GEMINI_API_KEY in the environment)
Input: data/teacher/batch<N>_ids.csv (from teacher_sample.py) and the sentence texts in data/parse10k/<year>/sentences.parquet.
Output: data/teacher/batch<N>_labels.parquet (sid, label or "invalid", token counts, cached, attempts; no key, no text).
The key comes only from the environment variable GEMINI_API_KEY and is never printed or written. Terminal output is aggregates
only. Results are cached by model, prompt hash and sentence in data/llm_cache, so a rerun costs nothing for finished sentences.
An invalid output is requested once more and then recorded as "invalid" (never guessed, never cached, so a rerun asks again).
The run stops cleanly when the cost of the calls made in this run (recorded tokens times the list prices of run_llm_baseline.py)
reaches --max-usd; up to --workers requests are already in flight at that moment, so the real total can be slightly higher.
"""
import argparse
import datetime
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import llm_gemini as G
import run_llm_baseline as RL
import teacher_sample as TS

FROZEN_PROMPT_SHA256 = "0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711"
EST_USD_PER_SENTENCE = 0.000714  # measured with --measure on 2026-11-21 (decisions.md)
DEFAULT_MAX_USD = 3.0
DEFAULT_WORKERS = 4
DEFAULT_PACE_S = 1.0  # sleep before every call of one worker: 4 workers give at most about 240 requests per minute
INVALID = RL.INVALID


def labels_path(batch, out_dir=TS.OUT_DIR):
    return os.path.join(out_dir, f"batch{batch}_labels.parquet")


def load_batch(batch, out_dir=TS.OUT_DIR, root=TS.DATA_ROOT, years=TS.YEARS):
    """Id frame joined with the sentence texts (text stays in memory only)."""
    p = TS.ids_path(batch, out_dir)
    if not os.path.exists(p):
        raise TS.StopRun(f"missing {p}; run teacher_sample.py --batch {batch} first")
    ids = pd.read_csv(p, dtype=str, keep_default_na=False)
    sent = TS.load_sentences(root, years)
    sent = sent[sent["sid"].isin(set(ids["sid"]))][["sid", "sentence"]].drop_duplicates("sid")
    df = ids.merge(sent, on="sid", how="left")
    if df["sentence"].isna().any():
        raise TS.StopRun(f"{int(df['sentence'].isna().sum())} sampled sentences are not in the parsed files")
    return df


def check_prompt():
    prompt, h = G.load_prompt()
    if h != FROZEN_PROMPT_SHA256:
        raise TS.StopRun("the prompt file does not match the frozen sha256; it must not be edited")
    return prompt, h


def make_classifier(prompt, pace_s, transport=None, sleep=None, cache_dir=G.CACHE_DIR):
    kw = {}
    if transport is not None:
        kw["transport"] = transport
    if sleep is not None:
        kw["sleep"] = sleep
    # usage_log=None: the token counts are kept in the output file and the cache; no shared file is appended to by threads.
    return G.GeminiClassifier(G.PRIMARY, prompt, pace_s=pace_s, cache_dir=cache_dir, usage_log=None, **kw)


def is_cached(cl, sentence):
    return os.path.exists(cl._cache_path(sentence))


def summarize(res, today=None, log=print):
    """Aggregates only. res: DataFrame with sid, label, section, year, tokens, cost_usd (new calls) and cached."""
    log(f"sentences with a result: {len(res)}; invalid: {int((res['label'] == INVALID).sum())}")
    log("counts by label: " + ", ".join(f"{k}: {v}" for k, v in res["label"].value_counts().items()))
    log("labels by section:\n" + pd.crosstab(res["section"], res["label"], margins=True).to_string())
    log("labels by filing year:\n" + pd.crosstab(res["year"], res["label"], margins=True).to_string())
    log(f"tokens (all results, cached included): input {int(res['input_tokens'].sum())}, output {int(res['output_tokens'].sum())}, "
        f"thinking {int(res['thinking_tokens'].sum())}")
    new = res[~res["cached"]]
    log(f"calls in this run: {len(new)} sentences; estimated cost of this run: {new['cost_usd'].sum():.4f} USD (E, list prices)")


def label_sentences(sentences, prompt, max_usd=DEFAULT_MAX_USD, workers=DEFAULT_WORKERS, pace_s=DEFAULT_PACE_S, transport=None,
                    sleep=None, cache_dir=G.CACHE_DIR, today=None):
    """Label a list of sentences with the primary model and the frozen prompt (cache, retries, cost cap as described above).
    Returns (results, stop reason or None); results[i] is a dict (label or "invalid", token counts, cached, attempts, cost_usd) for
    sentences[i], or None if that sentence was not reached because the run stopped. The key is read from the environment only."""
    today = today or datetime.date.today().isoformat()
    if not os.environ.get(G.KEY_ENV):
        raise TS.StopRun(f"environment variable {G.KEY_ENV} is not set")
    sentences = list(sentences)
    n = len(sentences)
    cl0 = make_classifier(prompt, pace_s, transport, sleep, cache_dir)
    cached = [is_cached(cl0, s) for s in sentences]
    lock, state = threading.Lock(), {"cost": 0.0, "stop": None}
    local = threading.local()

    def worker(i):
        if state["stop"]:
            return None
        if not hasattr(local, "cl"):
            local.cl = make_classifier(prompt, pace_s, transport, sleep, cache_dir)
        try:
            r = local.cl.classify(sentences[i])
        except (G.StopRun, G.ApiError) as e:
            with lock:
                state["stop"] = state["stop"] or f"stopped by an API failure: {e}"
            return None
        cost = 0.0 if r["cached"] else RL.cost_usd(G.PRIMARY, r["usage"], today)
        with lock:
            state["cost"] += cost
            if state["cost"] >= max_usd and not state["stop"]:
                state["stop"] = f"cost cap reached ({state['cost']:.4f} USD >= {max_usd} USD); the cache is kept"
        return {"label": r["label"] or INVALID, "input_tokens": r["usage"]["input"],
                "output_tokens": r["usage"]["output"], "thinking_tokens": r["usage"]["thinking"], "cached": r["cached"],
                "attempts": r["attempts"], "cost_usd": cost}

    order = sorted(range(n), key=lambda i: not cached[i])  # cached rows first: they cost nothing
    with ThreadPoolExecutor(max_workers=workers) as ex:
        outs = list(ex.map(worker, order))
    results = [None] * n
    for i, r in zip(order, outs):
        results[i] = r
    return results, state["stop"]


def run(batch, max_usd=DEFAULT_MAX_USD, workers=DEFAULT_WORKERS, pace_s=DEFAULT_PACE_S, dry_run=False, out_dir=TS.OUT_DIR,
        root=TS.DATA_ROOT, cache_dir=G.CACHE_DIR, transport=None, sleep=None, log=print, today=None):
    """Returns (result frame, stop reason or None). In dry-run mode nothing is called and the key is not read."""
    today = today or datetime.date.today().isoformat()
    prompt, phash = check_prompt()
    df = load_batch(batch, out_dir, root)
    cl0 = make_classifier(prompt, pace_s, transport, sleep, cache_dir)
    cached = [is_cached(cl0, s) for s in df["sentence"]]
    n, n_cached = len(df), sum(cached)
    if dry_run:
        log(f"DRY RUN (the key is not read, no request is made)")
        log(f"batch {batch}: {n} sentences, {n_cached} already in the cache, {n - n_cached} to call")
        log(f"model {G.PRIMARY}, prompt sha256 {phash}, one run per sentence, schema on")
        log(f"workers {workers}, pace {pace_s} s before each call per worker (at most {workers * 60 / pace_s:.0f} requests per minute)")
        log(f"estimated cost at {EST_USD_PER_SENTENCE} USD per sentence (M for the rate, E for the total): "
            f"all {n * EST_USD_PER_SENTENCE:.2f} USD, still to call {(n - n_cached) * EST_USD_PER_SENTENCE:.2f} USD; cap {max_usd} USD")
        log("sentences by section:\n" + df["section"].value_counts().to_string())
        log("sentences by filing year:\n" + df["year"].value_counts().sort_index().to_string())
        return None, None
    results, stop = label_sentences(list(df["sentence"]), prompt, max_usd, workers, pace_s, transport, sleep, cache_dir, today)
    out = [dict(sid=df["sid"].iloc[i], **r) for i, r in enumerate(results) if r is not None]
    res = pd.DataFrame(out, columns=["sid", "label", "input_tokens", "output_tokens", "thinking_tokens", "cached", "attempts", "cost_usd"])
    res["cached"] = res["cached"].astype(bool)  # an empty result must still filter correctly
    os.makedirs(out_dir, exist_ok=True)
    res.drop(columns=["cost_usd"]).to_parquet(labels_path(batch, out_dir), index=False)
    meta = df[["sid", "section", "year"]]
    summarize(res.merge(meta, on="sid"), today, log)
    log(f"{'COMPLETE' if len(res) == n else 'INCOMPLETE'}: {len(res)} of {n} sentences have a result; written to {labels_path(batch, out_dir)}")
    if stop:
        log("STOP: " + stop)
    return res, stop


def main(argv=None, transport=None, sleep=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch", type=int, required=True, choices=(1, 2))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--pace-s", type=float, default=DEFAULT_PACE_S)
    a = ap.parse_args(argv)
    if a.workers < 1 or a.pace_s < 0.06 * a.workers:  # keeps the rate under 1,000 requests per minute
        print("STOP: workers must be at least 1 and pace-s at least 0.06 times the workers (rate under 1,000 requests per minute)")
        return 1
    try:
        run(a.batch, a.max_usd, a.workers, a.pace_s, a.dry_run, transport=transport, sleep=sleep)
    except TS.StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
