"""Single-machine baseline: parse 10-K HTML files with N processes and print one RESULT line like spark/parse_job.py.

Reads from Cloud Storage:  python local_parse.py --bucket BUCKET --prefix raw/10-K/2025/ --procs 8
Reads from a local folder: python local_parse.py --local-dir data/dev/raw/10-K/2025 --procs 4
Outputs stats.parquet and sentences.parquet in --out (default /tmp/local_parse_out).
"""
import argparse
import os
import sys
import time
from multiprocessing import Pool

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_lib as P

STAT_COLS = ["accession", "total_chars", "len_1", "len_1a", "len_7", "ai_1", "ai_1a", "ai_7", "error"]
_state = {}


def init(bucket, local_dir):
    _state["local_dir"] = local_dir
    if not local_dir:
        from google.cloud import storage
        _state["bucket"] = storage.Client().bucket(bucket)


def proc(name):
    acc = os.path.basename(name).rsplit(".", 1)[0]
    stat = dict(accession=acc, total_chars=0, len_1=0, len_1a=0, len_7=0, ai_1=0, ai_1a=0, ai_7=0, error="")
    sents = []
    try:
        if _state["local_dir"]:
            data = open(os.path.join(_state["local_dir"], name), "rb").read()
        else:
            data = _state["bucket"].blob(name).download_as_bytes()
        text = P.html_to_text(data)
        secs = P.extract_sections(text)
        stat["total_chars"] = len(text)
        for key, sec in P.SECTION_NAME.items():
            ss = P.ai_sentences(secs[key])
            stat["len_" + key] = len(secs[key])
            stat["ai_" + key] = len(ss)
            sents += [(acc, sec, s) for s in ss]
    except Exception as e:
        stat["error"] = (type(e).__name__ + ": " + str(e))[:200]
    return stat, sents


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--local-dir")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="/tmp/local_parse_out")
    a = ap.parse_args()
    t0 = time.time()
    if a.local_dir:
        names = sorted(f for f in os.listdir(a.local_dir) if f.endswith((".htm", ".html", ".txt")))
    else:
        from google.cloud import storage
        names = sorted(b.name for b in storage.Client().list_blobs(a.bucket, prefix=a.prefix) if not b.name.endswith("/"))
    if a.limit:
        names = names[:a.limit]
    t_list = time.time() - t0
    stats, sents = [], []
    with Pool(a.procs, initializer=init, initargs=(a.bucket, a.local_dir)) as pool:
        for st, ss in pool.imap_unordered(proc, names, chunksize=4):
            stats.append(st)
            sents += ss
    t_proc = time.time() - t0 - t_list
    os.makedirs(a.out, exist_ok=True)
    sdf = pd.DataFrame(stats, columns=STAT_COLS)
    pdf = pd.DataFrame(sents, columns=["accession", "section", "sentence"])
    sdf.to_parquet(os.path.join(a.out, "stats.parquet"), index=False)
    pdf.to_parquet(os.path.join(a.out, "sentences.parquet"), index=False)
    elapsed = time.time() - t0
    by_sec = {k: int(v) for k, v in sorted(pdf.section.value_counts().items())}
    print(f"RESULT files={len(sdf)} errors={int((sdf.error != '').sum())} sentences={len(pdf)} by_section={by_sec} "
          f"total_chars={int(sdf.total_chars.sum())} elapsed_s={elapsed:.1f}", flush=True)
    print(f"timing: list {t_list:.1f}s | read and parse with {a.procs} processes {t_proc:.1f}s | write {elapsed - t_list - t_proc:.1f}s", flush=True)


if __name__ == "__main__":
    main()
