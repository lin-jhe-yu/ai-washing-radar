"""Apply the selected student to every AI sentence of the 10-K floor (filing years 2022 to 2026).

Run from the repository root (needs the sentence-transformers library and the model files; no API key; not run by the tests):
  python src/classify/student_apply.py --limit 2000        # smoke test on the first 2,000 sentences (writes a different file)
  python src/classify/student_apply.py                     # all sentences; resumable: an interrupted run continues
Student (docs/decisions.md 2026-11-22 "Student: encoder results, batch 2 not drawn, verdict"): the encoder is read from
docs/results/student_encoders_extension.json (never hard-coded; the run stops if the file is missing), loaded without remote code, with
its own "Classification" prompt if it has one (as in the comparison); logistic regression with the settings of docs/results/embeddings.md
(text only), trained on the 1,500 batch 1 teacher labels exactly as in student.py. An evaluation sentence in the training set stops the run.
Sentences are encoded in chunks; each finished chunk is stored on disk (data/student/emb_cache/, named by the model id, the prompt and the
chunk's sentence ids) and is never recomputed, so a rerun after an interruption continues where it stopped.
Output: data/student/sentence_labels.parquet (sid, year, section, accession, label, the three probabilities, in_train; no sentence text;
data/ is git-ignored). The terminal shows aggregates only.
"""
import argparse
import hashlib
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baselines as B
import embeddings as E
import eval_harness as H
import student as S
import student_encoders as SE
import teacher_sample as TS

OUT_DIR = "data/student"
OUT_NAME = "sentence_labels.parquet"
CHUNK_SIZE = 1000
THRESHOLDS = (0.5, 0.6, 0.7)
CLASSES = H.CLASSES
OUT_COLUMNS = ["sid", "year", "section", "accession", "label"] + [f"p_{c}" for c in sorted(CLASSES)] + ["in_train"]


class StopRun(Exception):
    pass


def selected_encoder(ext_json=SE.EXT_JSON):
    """The encoder selected by the extension run. Stops if the file is missing or names nothing."""
    res = SE.read_gold_result(ext_json)
    if not res or not isinstance(res.get("selected"), str) or not res["selected"].strip():
        raise StopRun(f"{ext_json} is missing or has no selected encoder; the selection is never hard-coded")
    return res["selected"]


def out_path(out_dir=OUT_DIR, limit=None):
    return os.path.join(out_dir, OUT_NAME if limit is None else f"sentence_labels_limit{limit}.parquet")


def chunk_path(cache_root, model_key, sids):
    """Cache file of one chunk: the directory is named by the model id and the prompt, the file by the chunk's sentence ids."""
    d = os.path.join(cache_root, hashlib.sha256(model_key.encode("utf-8")).hexdigest()[:16])
    return os.path.join(d, hashlib.sha256("\n".join(sids).encode("utf-8")).hexdigest()[:24] + ".npy")


def get_chunk(encoder, sentences, sids, model_key, cache_root):
    """Embeddings of one chunk and whether they were computed now (False: read from the cache). The write is atomic (no partial file)."""
    p = chunk_path(cache_root, model_key, sids)
    if os.path.exists(p):
        try:
            m = np.load(p)
            if m.shape[0] == len(sentences):
                return m, False
        except (OSError, ValueError):
            pass  # a damaged file is recomputed
    m = np.asarray(encoder.encode(sentences), dtype=np.float32)
    assert m.shape[0] == len(sentences), "embedding count does not match the sentence count"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp.npy"
    np.save(tmp, m)
    os.replace(tmp, p)
    return m, True


def train_student(train, encoder, model_key, emb_cache_dir):
    """Logistic regression with the registered settings on the teacher-labeled sentences (cached embeddings, as in student.py)."""
    lookup = E.embed_sentences(list(train["sentence"]), encoder, model_name=model_key, cache_dir=emb_cache_dir)
    x = np.vstack([lookup[s] for s in train["sentence"]])
    return LogisticRegression(**B.LOGREG_SETTINGS).fit(x, train["label"])


def aggregates(res, log=print):
    log(f"sentences: {len(res)}")
    log("counts by label: " + ", ".join(f"{k}: {v}" for k, v in res["label"].value_counts().items()))
    log("labels by section:\n" + pd.crosstab(res["section"], res["label"], margins=True).to_string())
    log("labels by filing year:\n" + pd.crosstab(res["year"], res["label"], margins=True).to_string())
    pmax = res[[c for c in res.columns if c.startswith("p_")]].max(axis=1)
    log("share of predictions with maximum probability below " +
        ", ".join(f"{t}: {100 * (pmax < t).mean():.1f}%" for t in THRESHOLDS))


def run(limit=None, chunk_size=CHUNK_SIZE, out_dir=OUT_DIR, root=TS.DATA_ROOT, teacher_dir=TS.OUT_DIR, eval_path=H.LABEL_PATH,
        ext_json=SE.EXT_JSON, emb_cache_dir=E.CACHE_DIR, loader=SE.load_encoder, clock=time.perf_counter, log=print, progress=True):
    t_start = clock()
    name = selected_encoder(ext_json)
    log(f"selected encoder (read from {ext_json}): {name}")
    encoder = loader(name)  # load_encoder never enables remote code; the prompt named Classification is used if the model has one
    model_key = SE.cache_key(encoder.model_id, encoder.prompt)
    log(f"prompt: {encoder.prompt_name or 'no prefix'}")
    train, counts, _ = S.load_training([1], teacher_dir, root)
    eval_df, _ = H.load_eval_data(eval_path)
    S.assert_no_eval_in_train(train["sentence"], eval_df["sentence"])
    clf = train_student(train, encoder, model_key, emb_cache_dir)
    log(f"student trained on {len(train)} teacher-labeled sentences ({counts['invalid']} invalid dropped); classes {list(clf.classes_)}")
    sent = TS.load_sentences(root).sort_values(["year", "pos"], kind="stable").reset_index(drop=True)
    if limit is not None:
        sent = sent.iloc[:limit].reset_index(drop=True)
    n = len(sent)
    if n == 0:
        raise StopRun("no sentences to label")
    cache_root = os.path.join(out_dir, "emb_cache")
    n_chunks = -(-n // chunk_size)
    log(f"{n} sentences in {n_chunks} chunks of {chunk_size}; encoder cache {cache_root}")
    try:
        from tqdm import tqdm
        bar = tqdm(total=n_chunks, desc="encode chunks", unit="chunk", leave=False) if progress else None
    except ImportError:
        bar = None
    probs, computed, projected = [], 0, None
    for k in range(n_chunks):
        part = sent.iloc[k * chunk_size:(k + 1) * chunk_size]
        t0 = clock()
        m, fresh = get_chunk(encoder, list(part["sentence"]), list(part["sid"]), model_key, cache_root)
        probs.append(clf.predict_proba(m))
        if fresh:
            computed += 1
            if projected is None:
                projected = (clock() - t0) * n_chunks
                log(f"first computed chunk (chunk {k + 1}): {clock() - t0:.1f} s; projected total encoding time {projected / 3600:.2f} h (E)")
        if bar is not None:
            bar.update(1)
        elif progress and (k + 1) * 20 // n_chunks > k * 20 // n_chunks:
            log(f"  chunk {k + 1} of {n_chunks} ({100 * (k + 1) // n_chunks}%)")
    if bar is not None:
        bar.close()
    p = np.vstack(probs)
    pred = clf.classes_[p.argmax(axis=1)]
    res = pd.DataFrame({"sid": sent["sid"], "year": sent["year"], "section": sent["section"], "accession": sent["accession"],
                        "label": pred})
    for j, c in enumerate(clf.classes_):
        res[f"p_{c}"] = p[:, j].astype(np.float32)
    res["in_train"] = sent["sid"].isin(set(train["sid"])).to_numpy()
    res = res[OUT_COLUMNS]
    assert len(res) == n and res["label"].value_counts().sum() == n, "label counts must equal the number of sentences"
    os.makedirs(out_dir, exist_ok=True)
    path = out_path(out_dir, limit)
    res.to_parquet(path, index=False)
    aggregates(res, log)
    log(f"chunks encoded in this run: {computed}, read from the cache: {n_chunks - computed}")
    log(f"{int(res['in_train'].sum())} of these sentences are in the training set (their predictions are in-sample)")
    log(f"elapsed: {clock() - t_start:.1f} s")
    log(f"written: {path}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, help="smoke test on the first N sentences (writes sentence_labels_limit<N>.parquet)")
    ap.add_argument("--chunk-size", type=int, default=CHUNK_SIZE)
    a = ap.parse_args(argv)
    if a.chunk_size < 1 or (a.limit is not None and a.limit < 1):
        print("STOP: --chunk-size and --limit must be positive")
        return 1
    try:
        run(limit=a.limit, chunk_size=a.chunk_size)
    except (StopRun, S.StopRun, TS.StopRun, SE.StopRun, SE.Unavailable) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
