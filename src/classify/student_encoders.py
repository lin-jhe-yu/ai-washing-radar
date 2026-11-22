"""Encoder comparison for the student, as pre-registered in docs/decisions.md (2026-11-22 "Student encoder comparison: pre-registration").

Run from the repository root (needs the sentence-transformers library and network access to download the models):
  python src/classify/student.py --compare-encoders            # the registered procedure; writes docs/results/student_encoders.md
  python src/classify/student.py --compare-encoders --force --reason "text"   # only to repeat the gold step; the reason is recorded
Procedure: candidates (fixed, no others) are loaded without trust_remote_code (never enabled); each one's own sentence-transformers
"classification" prompt is used if its files have one, otherwise no prefix (nothing is guessed). Per loadable candidate: encoding
time on 1,000 sentences projected linearly to 145,414 sentences (a projection above 3 hours excludes the candidate), then the student
(logistic regression, settings of docs/results/embeddings.md) is trained on batch 1 and scored by macro-F1 on the evaluation sentences
that are not gold sentences (the 54 rows of the gold sheet; their owner labels are not read for the selection). The best point value
is selected (ties go to the smaller model). Only the selected candidate is then evaluated on the owner gold labels, exactly once: the
result is stored in docs/results/student_encoders_gold.json and a rerun is refused unless --force is given with a reason.
Aggregates only; sentence text is never printed or written. The embedding cache key contains the model id and the prompt text.
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import embeddings as E
import eval_harness as H
import gold_compare as GCmp
import student as S

MINILM = "sentence-transformers/all-MiniLM-L6-v2"
CANDIDATES = (MINILM, "Alibaba-NLP/gte-modernbert-base", "google/embeddinggemma-300m", "Qwen/Qwen3-Embedding-0.6B")
RESERVE = "BAAI/bge-base-en-v1.5"
GTE = "Alibaba-NLP/gte-modernbert-base"
GEMMA = "google/embeddinggemma-300m"
AMENDED_MAX_HOURS = 4.0  # Amendment 1 (decisions.md): the speed rule is 4 hours instead of 3
AMENDMENT_HEADING = "Student encoder comparison: Amendment 1 (before any gte-modernbert score is seen)"
STORED_SELECT = {MINILM: 79.6, GEMMA: 84.6}  # macro-F1 on the 180 non-gold sentences, reused unchanged (Amendment 1)
# MiniLM student on batch 1 (docs/results/student.md, M): macro-F1 on the 234 and on the gold 52, with the cik bootstrap interval.
MINILM_STORED = {"234": (78.8, 72.7, 84.6), "gold": (55.3, 40.2, 68.8)}
SPEED_N = 1000
FULL_N = 145414
MAX_HOURS = 3.0
GOLD_JSON = "docs/results/student_encoders_gold.json"
EXT_JSON = "docs/results/student_encoders_extension.json"
EXT_MD = "docs/results/student_encoders_extension.md"
DECISIONS_PATH = "docs/decisions.md"
OUT_PATH = "docs/results/student_encoders.md"
CLASSES = H.CLASSES
pct = S.pct


class StopRun(Exception):
    pass


class Unavailable(Exception):
    """A candidate cannot be loaded; the message is a short reason without any secret."""


def cache_key(model_id, prompt):
    """Name under which embeddings are cached: the model id, plus the prompt text if one is used (so a different model or a
    different prompt never reuses a cache file). Without a prompt the key is the model id alone (the existing MiniLM cache stays valid)."""
    return model_id if not prompt else f"{model_id}\nprompt:{prompt}"


def classification_prompt(prompts):
    """(name, text) of the prompt named 'classification' (any case) in the model's own configuration, else (None, None). Nothing is guessed."""
    for name, text in (prompts or {}).items():
        if str(name).lower() == "classification" and isinstance(text, str) and text.strip():
            return name, text
    return None, None


class PromptEncoder:
    """A loaded sentence-transformers model with its own classification prompt (or none). Same encode() as embeddings.SentenceEncoder."""

    def __init__(self, model, model_id, batch_size=E.BATCH_SIZE):
        self.model, self.model_id, self.batch_size = model, model_id, batch_size
        self.show_progress = False  # switched on by the progress wrapper; the library's own bar shows batches, never text
        self.prompt_name, self.prompt = classification_prompt(getattr(model, "prompts", None))
        try:
            self.n_params = int(sum(p.numel() for p in model.parameters()))
        except Exception:
            self.n_params = None

    def encode(self, sentences):
        kw = {"prompt": self.prompt} if self.prompt else {}
        return np.asarray(self.model.encode(list(sentences), batch_size=self.batch_size, normalize_embeddings=True,
                                            show_progress_bar=bool(self.show_progress), **kw))


def load_encoder(model_id, device=E.DEVICE, trust_remote_code=False):
    """Load a model. Remote code is never enabled: a request for it is refused, and a model that needs it is reported as unavailable."""
    if trust_remote_code:
        raise ValueError("remote code is never enabled for the encoder comparison")
    try:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(model_id, device=device, trust_remote_code=False)
    except Exception as e:  # the reason names the error class only; messages may contain paths or URLs
        text = str(e).lower()
        if "trust_remote_code" in text or "remote code" in text:
            raise Unavailable("needs remote code, which is never enabled") from None
        if any(k in text for k in ("gated", "401", "403", "access to model", "restricted")):
            raise Unavailable("gated or not downloadable without access") from None
        raise Unavailable(f"could not be loaded ({type(e).__name__})") from None
    return PromptEncoder(model, model_id)


def read_gold_result(path=GOLD_JSON):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


def final_selected(path=GOLD_JSON, ext_path=None):
    """The encoder in force: the one selected by the extension run if there is one, else the one of the first comparison."""
    ext_path = ext_path if ext_path is not None else (EXT_JSON if path == GOLD_JSON else None)
    ext = read_gold_result(ext_path) if ext_path else None
    if ext and ext.get("selected"):
        return ext["selected"]
    res = read_gold_result(path)
    return res.get("selected") if res else None


def allowed_encoder(name, path=GOLD_JSON, ext_path=None):
    """student.py --encoder: MiniLM, or the candidate selected by the comparison (gold is evaluated only for the selected one)."""
    return name == MINILM or (name is not None and final_selected(path, ext_path) == name)


def speed(encoder, sentences, clock=time.perf_counter, n=SPEED_N, full_n=FULL_N):
    """Encoding time of up to n sentences (the cache is bypassed) and the linear projection to full_n sentences (E)."""
    pool = list(sentences)[:n]
    t0 = clock()
    encoder.encode(pool)
    secs = clock() - t0
    return {"n": len(pool), "seconds": secs, "projected_seconds": secs / len(pool) * full_n}


class _Progress:
    """Proxy around an encoder that shows progress while encoding and forwards every attribute (so the cache key does not change).
    A real PromptEncoder uses the library's own bar; any other encoder is called in chunks with a tqdm bar, or a plain line every
    5 percent if tqdm is missing. Only counts and percentages are printed, never sentence text."""

    def __init__(self, encoder, say, chunk=64):
        self._enc, self._say, self._chunk, self.label = encoder, say, chunk, "encoding"

    def __getattr__(self, name):
        return getattr(self._enc, name)

    def encode(self, sentences):
        sentences = list(sentences)
        if hasattr(self._enc, "show_progress"):
            self._enc.show_progress = True
            try:
                return self._enc.encode(sentences)
            finally:
                self._enc.show_progress = False
        try:
            from tqdm import tqdm
            bar = tqdm(total=len(sentences), desc=self.label, unit="sent", leave=False)
        except ImportError:
            bar = None
        parts, done, nxt = [], 0, 5
        for i in range(0, len(sentences), self._chunk):
            part = sentences[i:i + self._chunk]
            parts.append(np.asarray(self._enc.encode(part)))
            done += len(part)
            if bar is not None:
                bar.update(len(part))
            else:
                while nxt <= 100 and done * 100 >= nxt * len(sentences):
                    self._say(f"    {self.label}: {nxt}%")
                    nxt += 5
        if bar is not None:
            bar.close()
        return np.vstack(parts) if parts else np.zeros((0, 0))


OVERVIEW = ("stages per candidate: load, speed test (1,000 sentences), encode (training sentences, then evaluation sentences), "
            "train, score non-gold; then select; then gold once, for the selected candidate only")


def fit_all(encoder, train, eval_df, cache_dir, say=None, wall=time.perf_counter):
    """Predictions for every evaluation sentence of a student trained on `train` with this encoder (cached embeddings)."""
    key = cache_key(encoder.model_id, encoder.prompt)
    say = say or (lambda m: None)
    lookup = {}
    for name, sents in (("training", list(train["sentence"])), ("evaluation", list(eval_df["sentence"]))):
        uniq = list(dict.fromkeys(sents))
        cached = os.path.exists(E._cache_path(uniq, key, cache_dir))
        if hasattr(encoder, "label"):
            encoder.label = f"encoding {name}"
        t0 = wall()
        lookup.update(E.embed_sentences(sents, encoder, model_name=key, cache_dir=cache_dir))
        say(f"  encode {len(uniq)} {name} sentences{' (from the cache)' if cached else ''}: {wall() - t0:.1f} s")
    t0 = wall()
    pred = np.asarray(S.fit_predict(train, eval_df, lookup), dtype=object)
    say(f"  train and predict: {wall() - t0:.1f} s")
    return pred


def select(rows):
    """rows: dicts with macro_f1_select, n_params, projected_seconds (eligible candidates only). Highest point value; ties go to the
    smaller model (fewer parameters; if unknown, the shorter projected time)."""
    def key(r):
        return (-r["macro_f1_select"], r["n_params"] if r["n_params"] is not None else float("inf"), r["projected_seconds"])
    return min(rows, key=key)


def compare(train, eval_df, gold, loader=load_encoder, candidates=CANDIDATES, reserve=RESERVE, cache_dir=E.CACHE_DIR,
            clock=time.perf_counter, n_boot=H.N_BOOT, speed_n=SPEED_N, full_n=FULL_N, max_hours=MAX_HOURS,
            gold_json=GOLD_JSON, force=False, reason="", log=print, progress=False, wall=time.perf_counter):
    """The registered procedure. progress=True only adds progress lines and timings; it changes no result. Returns a dict with all aggregates and writes gold_json. Pure apart from the cache and gold_json."""
    old = read_gold_result(gold_json)
    if old and not (force and reason.strip()):
        raise StopRun(f"{gold_json} exists: the gold step was already done once; a rerun needs --force and --reason \"...\"")
    if force and not reason.strip():
        raise StopRun("--force needs a recorded reason")
    S.assert_no_eval_in_train(train["sentence"], eval_df["sentence"])
    gold_ids = {int(i) for i in gold["eval_id"]}  # only the ids are used for the selection, never the owner labels
    non_gold = np.array([int(i) not in gold_ids for i in eval_df["id"]])
    recs = []
    say = log if progress else (lambda m: None)
    t_start = wall()
    say(OVERVIEW)

    def try_load(mid, reserve_flag=False):
        t0 = wall()
        say(f"{'reserve candidate' if reserve_flag else f'candidate {len(recs) + 1} of {len(candidates)}'}: {mid}")
        try:
            enc = loader(mid)
            recs.append({"id": mid, "reserve": reserve_flag, "encoder": _Progress(enc, say) if progress else enc,
                         "status": "loaded", "reason": ""})
            say(f"  load: {wall() - t0:.1f} s")
        except Unavailable as e:
            recs.append({"id": mid, "reserve": reserve_flag, "encoder": None, "status": "unavailable", "reason": str(e)})
            say(f"  load: unavailable ({e}), {wall() - t0:.1f} s")

    for mid in candidates:
        try_load(mid)
    if reserve and any(r["status"] == "unavailable" for r in recs if r["id"] != candidates[0]):
        try_load(reserve, True)
    preds = {}
    for r in recs:
        if r["status"] != "loaded":
            continue
        enc = r["encoder"]
        r.update(prompt_name=enc.prompt_name, prompt=enc.prompt, n_params=enc.n_params)
        if hasattr(enc, "label"):
            enc.label = "speed test"
        t0 = wall()
        r["speed"] = speed(enc, train["sentence"], clock, speed_n, full_n)
        say(f"  speed test, {r['speed']['n']} sentences: {wall() - t0:.1f} s")
        r["projected_seconds"] = r["speed"]["projected_seconds"]
        if r["projected_seconds"] > max_hours * 3600:
            r["status"] = "excluded (too slow)"
            continue
        pred = fit_all(enc, train, eval_df, cache_dir, say, wall)
        t0 = wall()
        m = H.metrics(eval_df["label"][non_gold], pred[non_gold], CLASSES)
        r.update(macro_f1_select=m["macro_f1"], accuracy_select=m["accuracy"], status="eligible")
        say(f"  score non-gold: {wall() - t0:.1f} s")
        preds[r["id"]] = pred
    eligible = [r for r in recs if r["status"] == "eligible"]
    if not eligible:
        raise StopRun("no candidate is eligible (all unavailable or too slow)")
    sel = select(eligible)
    say(f"select: {sel['id']}")
    pred = preds[sel["id"]]
    # gold step: exactly once, only for the selected candidate (the predictions come from the same fit)
    t0 = wall()
    g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
    pos = {int(i): k for k, i in enumerate(eval_df["id"])}
    gpred = pred[[pos[int(i)] for i in g3["eval_id"]]]
    m234, mgold = H.metrics(eval_df["label"], pred, CLASSES), H.metrics(g3["owner_label"], gpred, CLASSES)
    boot, _ = GCmp.cluster_boot(eval_df["cik"], {"234": (eval_df["label"], pred)}, CLASSES, n_boot)
    bg, _ = GCmp.cluster_boot(g3["cik"], {"gold": (g3["owner_label"], gpred)}, CLASSES, n_boot)
    boot.update(bg)
    v = S.verdict(100 * m234["macro_f1"], 100 * mgold["macro_f1"])
    say(f"gold once ({sel['id']}): {wall() - t0:.1f} s")
    gold_res = {"selected": sel["id"], "prompt_name": sel["prompt_name"], "n_eval": len(eval_df), "n_gold": len(g3),
                "macro_f1_234": m234["macro_f1"], "accuracy_234": m234["accuracy"],
                "macro_f1_gold": mgold["macro_f1"], "accuracy_gold": mgold["accuracy"],
                "interval_234": list(boot["234"]["macro_f1"][1:]), "interval_gold": list(boot["gold"]["macro_f1"][1:]),
                "rule_a_met": bool(v["a"]), "rule_b_met": bool(v["b"]), "accepted": bool(v["accepted"])}
    if old:
        gold_res["force_reason"] = reason.strip()
        gold_res["superseded"] = {k: old[k] for k in old if k != "superseded"} | {"superseded": old.get("superseded")}
    os.makedirs(os.path.dirname(gold_json) or ".", exist_ok=True)
    with open(gold_json, "w", encoding="utf-8") as f:
        json.dump(gold_res, f, indent=1)
    res = {"recs": [{k: v for k, v in r.items() if k != "encoder"} for r in recs], "selected": sel["id"], "gold": gold_res,
           "n_train": len(train), "n_select": int(non_gold.sum()), "max_hours": max_hours}
    for r in res["recs"]:
        sp = r.get("speed")
        log(f"{r['id']}: {r['status']}" + (f" ({r['reason']})" if r["reason"] else "") +
            (f"; prompt: {r['prompt_name'] or 'no prefix'}; encoding {sp['n']} sentences took {sp['seconds']:.1f} s, projected for "
             f"{full_n} sentences {sp['projected_seconds'] / 3600:.2f} h (E)" if sp else ""))
        if "macro_f1_select" in r:
            log(f"  macro-F1 on the {res['n_select']} non-gold evaluation sentences: {pct(r['macro_f1_select'])}")
    log(f"SELECTED: {sel['id']}")
    g = gold_res
    log(f"selected candidate on the 234: macro-F1 {pct(g['macro_f1_234'])} [{pct(g['interval_234'][0])} to {pct(g['interval_234'][1])}]; "
        f"owner gold ({g['n_gold']}): macro-F1 {pct(g['macro_f1_gold'])} [{pct(g['interval_gold'][0])} to {pct(g['interval_gold'][1])}]")
    if progress:
        log(f"total elapsed: {wall() - t_start:.1f} s")
    log(f"rule (a) {'met' if g['rule_a_met'] else 'NOT met'}, rule (b) {'met' if g['rule_b_met'] else 'NOT met'}: "
        f"ENCODER VERDICT: {'ACCEPTED' if g['accepted'] else 'NOT ACCEPTED'} (point values)")
    return res


def build_report(res):
    """Markdown, aggregates only. The prompt texts are model configuration, not sentence text."""
    g = res["gold"]
    L = ["# Student encoder comparison", "",
         "Aggregates only, no sentence text. Values are percentages. M = measured, E = projection. Rule: docs/decisions.md "
         "2026-11-22 \"Student encoder comparison: pre-registration\". Student: logistic regression with the settings of "
         "docs/results/embeddings.md, text only, trained on batch 1 (" f"{res['n_train']} teacher-labeled sentences). "
         f"Selection set: {res['n_select']} evaluation sentences that are not gold sentences, existing labels.", "",
         "| candidate | status | prompt | parameters | encoding time, 1,000 sentences | projected for 145,414 (E) | macro-F1 on selection set |",
         "|---|---|---|---|---|---|---|"]
    for r in res["recs"]:
        sp = r.get("speed")
        L.append(f"| {r['id']}{' (reserve)' if r['reserve'] else ''} | {r['status']}{': ' + r['reason'] if r['reason'] else ''} | "
                 f"{r.get('prompt_name') or ('no prefix' if sp else 'n/a')} | {r.get('n_params') or 'n/a'} | "
                 f"{'%.1f s' % sp['seconds'] if sp else 'n/a'} | {'%.2f h' % (sp['projected_seconds'] / 3600) if sp else 'n/a'} | "
                 f"{pct(r['macro_f1_select']) if 'macro_f1_select' in r else 'n/a'} |")
    L += ["", "Prompts used (from each model's own files, never guessed):", ""]
    for r in res["recs"]:
        if r["status"] != "unavailable":
            L.append(f"- {r['id']}: " + (f"`{r['prompt_name']}` = {r['prompt']!r}" if r.get("prompt") else "no usable classification prompt in the model files: no prefix"))
    L += ["", f"Speed rule: a projection above {res['max_hours']} hours excludes a candidate from the selection.",
          f"Selected (highest point value, ties to the smaller model): **{res['selected']}**.", "",
          "## Gold step (selected candidate only, done once)", "",
          "| evaluation | n | accuracy | macro-F1 [95% cik bootstrap interval] |", "|---|---|---|---|",
          f"| 234 evaluation sentences, existing labels | {g['n_eval']} | {pct(g['accuracy_234'])} | {pct(g['macro_f1_234'])} [{pct(g['interval_234'][0])} to {pct(g['interval_234'][1])}] |",
          f"| owner gold labels, three classes | {g['n_gold']} | {pct(g['accuracy_gold'])} | {pct(g['macro_f1_gold'])} [{pct(g['interval_gold'][0])} to {pct(g['interval_gold'][1])}] |", "",
          "Reference, MiniLM student with batch 1 (docs/results/student.md): 78.8 on the 234 and 55.3 on the gold sentences.", "",
          f"- (a) macro-F1 on the 234 at least {S.MIN_MACRO_F1_234}: {pct(g['macro_f1_234'])} -> {'met' if g['rule_a_met'] else 'NOT met'}",
          f"- (b) macro-F1 on the gold sentences at least {S.MIN_MACRO_F1_GOLD}: {pct(g['macro_f1_gold'])} -> {'met' if g['rule_b_met'] else 'NOT met'}",
          f"- ENCODER VERDICT (point values): {'ACCEPTED' if g['accepted'] else 'NOT ACCEPTED'}"]
    if g.get("force_reason"):
        L += ["", f"This gold step was repeated with --force. Recorded reason: {g['force_reason']}. The earlier result is kept in "
              f"{GOLD_JSON} under \"superseded\"."]
    L += ["", "Limits: n = 52 gold sentences, interval about plus or minus 14 points; one training run per candidate; the selection set is small "
          "and its labels are mostly from AI labelers; leaderboard scores were not used; encoding times are projections on this machine (E).", ""]
    return "\n".join(L)


def main_compare(force=False, reason="", log=print):
    """CLI body: loads the real data, runs the registered procedure, writes the report."""
    train, counts, _ = S.load_training([1])
    eval_df, _ = H.load_eval_data()
    gold = GCmp.load_gold(GCmp.SHEET_PATH, GCmp.KEY_PATH, eval_df)
    res = compare(train, eval_df, gold, force=force, reason=reason, log=log, progress=True)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(build_report(res))
    log(f"written: {OUT_PATH} and {GOLD_JSON}")
    return res


# ---------------------------------------------------------------- extension run (Amendment 1)
def amendment_present(path=DECISIONS_PATH):
    return os.path.exists(path) and ("## 2026-11-22 " + AMENDMENT_HEADING) in open(path, encoding="utf-8").read()


def read_stored(report_path=OUT_PATH, gold_json=GOLD_JSON):
    """Stored results of the first comparison: {id: {select, n_params, proj, '234': (point, low, high), 'gold': (...)}}, percentages.
    Reads the report table (selection values) and the stored gold file (EmbeddingGemma); MiniLM's 234 and gold values are the constants
    above. Stops if a file is missing or a value differs from the one named in Amendment 1."""
    if not os.path.exists(report_path):
        raise StopRun(f"missing {report_path}: the first comparison must have been run")
    rows = {}
    for line in open(report_path, encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 7 and cells[0] in (MINILM, GEMMA, GTE):
            try:
                rows[cells[0]] = {"select": float(cells[6]), "n_params": int(cells[3]), "proj": cells[5]}
            except ValueError:
                pass
    gold = read_gold_result(gold_json)
    if not gold or gold.get("selected") != GEMMA:
        raise StopRun(f"{gold_json} is missing or does not name {GEMMA} as the selected candidate")
    for mid, want in STORED_SELECT.items():
        if mid not in rows or rows[mid]["select"] != want:
            raise StopRun(f"stored 180-sentence value of {mid} differs from Amendment 1 ({want})")
    r1 = lambda x: round(100 * x, 1)
    rows[GEMMA]["234"] = (r1(gold["macro_f1_234"]), *map(r1, gold["interval_234"]))
    rows[GEMMA]["gold"] = (r1(gold["macro_f1_gold"]), *map(r1, gold["interval_gold"]))
    rows[MINILM].update(MINILM_STORED)
    return {k: rows[k] for k in (MINILM, GEMMA)} | ({GTE: rows[GTE]} if GTE in rows else {})


def select_amended(values):
    """values: {id: {'select': percent, 'n_params': int or None}}. Highest 180-sentence macro-F1 compared at one decimal (the stored values
    have one decimal); ties go to the smaller model. Reads nothing about gold."""
    return min(values, key=lambda k: (-round(values[k]["select"], 1), values[k]["n_params"] if values[k]["n_params"] is not None else float("inf")))


def extend(train, eval_df, gold, stored, name=GTE, loader=load_encoder, cache_dir=E.CACHE_DIR, clock=time.perf_counter,
           wall=time.perf_counter, n_boot=H.N_BOOT, speed_n=SPEED_N, full_n=FULL_N, max_hours=AMENDED_MAX_HOURS,
           decisions_path=DECISIONS_PATH, ext_json=EXT_JSON, force=False, reason="", log=print, progress=False):
    """Amendment 1: score gte-modernbert once, select among the three by the 180-sentence value, apply the registered rules to the
    selected encoder. stored: result of read_stored(). Writes ext_json; the stored results of the first comparison are not touched."""
    if name != GTE:
        raise StopRun(f"only {GTE} can be added (the registered list)")
    if not amendment_present(decisions_path):
        raise StopRun(f"{decisions_path} has no entry \"{AMENDMENT_HEADING}\": register the amendment first")
    old = read_gold_result(ext_json)
    if old and not (force and reason.strip()):
        raise StopRun(f"{ext_json} exists: the extension was already run; a rerun needs --force and --reason \"...\"")
    if force and not reason.strip():
        raise StopRun("--force needs a recorded reason")
    S.assert_no_eval_in_train(train["sentence"], eval_df["sentence"])
    say = log if progress else (lambda m: None)
    t_start = wall()
    say(f"extension run (Amendment 1): load, speed test (1,000 sentences), encode (training, evaluation), train, score non-gold; "
        f"then select among three; then verdict for the selected encoder")
    say(f"candidate: {name}")
    t0 = wall()
    try:
        enc = loader(name)
    except Unavailable as e:
        raise StopRun(f"{name} cannot be loaded ({e}); nothing was computed and nothing was written") from None
    say(f"  load: {wall() - t0:.1f} s")
    if progress:
        enc = _Progress(enc, say)
        enc.label = "speed test"
    t0 = wall()
    sp = speed(enc, train["sentence"], clock, speed_n, full_n)
    say(f"  speed test, {sp['n']} sentences: {wall() - t0:.1f} s")
    rec = {"speed": sp, "projected_seconds": sp["projected_seconds"], "prompt_name": enc.prompt_name, "prompt": enc.prompt,
           "n_params": enc.n_params}
    values = {k: {"select": v["select"], "n_params": v["n_params"]} for k, v in stored.items() if k != GTE}
    pred = None
    if sp["projected_seconds"] > max_hours * 3600:
        rec["status"] = "excluded (too slow)"
    else:
        pred = fit_all(enc, train, eval_df, cache_dir, say, wall)
        gold_ids = {int(i) for i in gold["eval_id"]}  # ids only: the selection never reads a gold label
        non_gold = np.array([int(i) not in gold_ids for i in eval_df["id"]])
        t0 = wall()
        m180 = H.metrics(eval_df["label"][non_gold], pred[non_gold], CLASSES)
        rec.update(status="eligible", select=100 * m180["macro_f1"])
        values[name] = {"select": rec["select"], "n_params": rec["n_params"]}
        say(f"  score non-gold: {wall() - t0:.1f} s")
    selected = select_amended(values)
    say(f"select: {selected}")
    cands = {k: dict(v) for k, v in stored.items() if k != GTE}
    if pred is not None:  # gold labels are read only now, after the selection; the scores are reported, never used for the choice
        g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
        pos = {int(i): k for k, i in enumerate(eval_df["id"])}
        gpred = pred[[pos[int(i)] for i in g3["eval_id"]]]
        m234, mgold = H.metrics(eval_df["label"], pred, CLASSES), H.metrics(g3["owner_label"], gpred, CLASSES)
        boot, _ = GCmp.cluster_boot(eval_df["cik"], {"234": (eval_df["label"], pred)}, CLASSES, n_boot)
        bg, _ = GCmp.cluster_boot(g3["cik"], {"gold": (g3["owner_label"], gpred)}, CLASSES, n_boot)
        r1 = lambda x: round(100 * x, 1)
        cands[name] = {"select": rec["select"], "n_params": rec["n_params"], "proj": f"{sp['projected_seconds'] / 3600:.2f} h",
                       "234": (r1(m234["macro_f1"]), r1(boot["234"]["macro_f1"][1]), r1(boot["234"]["macro_f1"][2])),
                       "gold": (r1(mgold["macro_f1"]), r1(bg["gold"]["macro_f1"][1]), r1(bg["gold"]["macro_f1"][2]))}
        say(f"  gold report-only score: computed after the selection")
    v = S.verdict(cands[selected]["234"][0], cands[selected]["gold"][0])
    res = {"selected": selected, "gte": rec, "candidates": cands, "n_train": len(train), "n_select": int(len(eval_df) - len(gold)),
           "max_hours": max_hours, "n_gold": int((gold["owner_label"] != "not_ai").sum()),
           "rule_a_met": bool(v["a"]), "rule_b_met": bool(v["b"]), "accepted": bool(v["accepted"])}
    out = json.loads(json.dumps(res, default=lambda o: None if o is None else str(o)))
    out["gte"].pop("prompt", None)
    if old:
        out["force_reason"] = reason.strip()
        out["superseded"] = {k: old[k] for k in old if k != "superseded"} | {"superseded": old.get("superseded")}
    os.makedirs(os.path.dirname(ext_json) or ".", exist_ok=True)
    with open(ext_json, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    res["force_reason"] = out.get("force_reason")
    for k, c in cands.items():
        log(f"{k}: 180 non-gold {c['select']:.1f}" + (f"; 234 {c['234'][0]}; gold (report only) {c['gold'][0]}" if "234" in c else ""))
    log(f"{name}: {rec['status']}; encoding {sp['n']} sentences took {sp['seconds']:.1f} s, projected for {full_n} sentences "
        f"{sp['projected_seconds'] / 3600:.2f} h (E)")
    log(f"SELECTED: {selected}" + (f" (applying it to all {full_n} sentences takes about {sp['projected_seconds'] / 3600:.1f} h, E)" if selected == name else ""))
    if progress:
        log(f"total elapsed: {wall() - t_start:.1f} s")
    log(f"rule (a) {'met' if v['a'] else 'NOT met'}, rule (b) {'met' if v['b'] else 'NOT met'}: "
        f"ENCODER VERDICT for {selected}: {'ACCEPTED' if v['accepted'] else 'NOT ACCEPTED'} (point values)")
    return res


def build_extension_report(res):
    """Markdown, aggregates only. Gold is marked report-only."""
    ci = lambda t: f"{t[0]:.1f} [{t[1]:.1f} to {t[2]:.1f}]"
    L = ["# Student encoder comparison: extension run (Amendment 1)", "",
         "Aggregates only, no sentence text. Values are percentages. M = measured, E = projection. Rule: docs/decisions.md "
         "\"Student encoder comparison: Amendment 1 (before any gte-modernbert score is seen)\": the speed rule is "
         f"{res['max_hours']} hours; the choice among the three candidates uses only the macro-F1 on the {res['n_select']} non-gold "
         "evaluation sentences against the existing labels (compared at one decimal, ties to the smaller model). The stored values of "
         "MiniLM and EmbeddingGemma are reused unchanged from docs/results/student_encoders.md. Student: logistic regression with the "
         f"settings of docs/results/embeddings.md, text only, trained on batch 1 ({res['n_train']} teacher-labeled sentences).", "",
         "| candidate | parameters | projected encoding time for 145,414 (E) | macro-F1, 180 non-gold sentences (selection) | macro-F1, 234 sentences [95% interval] | macro-F1, owner gold 52 [95% interval] (REPORT ONLY, not used for the choice) |",
         "|---|---|---|---|---|---|"]
    for k, c in res["candidates"].items():
        L.append(f"| {k} | {c['n_params']} | {c['proj']} | {c['select']:.1f} | {ci(c['234'])} | {ci(c['gold'])} |"
                 if "234" in c else f"| {k} | {c['n_params']} | {c['proj']} | n/a | n/a | n/a |")
    g = res["gte"]
    L += ["", f"{GTE}: {g['status']}; prompt: {g.get('prompt_name') or 'no prefix'}; encoding {g['speed']['n']} sentences took "
          f"{g['speed']['seconds']:.1f} s, projected {g['speed']['projected_seconds'] / 3600:.2f} h for 145,414 sentences (E).", "",
          f"Selected: **{res['selected']}**.", "",
          f"- (a) macro-F1 on the 234 at least {S.MIN_MACRO_F1_234}: {res['candidates'][res['selected']]['234'][0]:.1f} -> {'met' if res['rule_a_met'] else 'NOT met'}",
          f"- (b) macro-F1 on the gold sentences at least {S.MIN_MACRO_F1_GOLD}: {res['candidates'][res['selected']]['gold'][0]:.1f} -> {'met' if res['rule_b_met'] else 'NOT met'}",
          f"- ENCODER VERDICT for the selected encoder (point values): {'ACCEPTED' if res['accepted'] else 'NOT ACCEPTED'}", ""]
    if res.get("force_reason"):
        L += [f"This extension run was repeated with --force. Recorded reason: {res['force_reason']}. The earlier result is kept in {EXT_JSON} under \"superseded\".", ""]
    L += ["The gold set has now been looked at for three candidates. Its interval is about plus or minus 14 points, so differences of a few points "
          "cannot be told apart, and the gold score of the selected candidate is somewhat optimistic because the same 52 sentences were used to compare "
          "candidates. The choice was fixed by the 180-sentence score before any gold score of gte-modernbert was computed and is not revised.", ""]
    return "\n".join(L)


def main_extend(name, force=False, reason="", log=print):
    """CLI body of student.py --extend-encoder."""
    stored = read_stored()
    train, counts, _ = S.load_training([1])
    eval_df, _ = H.load_eval_data()
    gold = GCmp.load_gold(GCmp.SHEET_PATH, GCmp.KEY_PATH, eval_df)
    res = extend(train, eval_df, gold, stored, name=name, force=force, reason=reason, log=log, progress=True)
    with open(EXT_MD, "w", encoding="utf-8") as f:
        f.write(build_extension_report(res))
    log(f"written: {EXT_MD} and {EXT_JSON}")
    return res
