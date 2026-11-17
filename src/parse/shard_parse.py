"""Parse 8-K Parquet shards with the shared parser (parse_lib), one result row per filing.

Shard columns: accession, cik, form, filing_date, report_date, year, items, primary_document, http_status, n_bytes, content.
Rows with http_status other than 200 are skipped and counted. A parse failure is recorded in the error column, never raised.
8-K filings have no Item sectioning here: every sentence gets the constant section "8-K". Text extraction, sentence splitting
and AI keyword matching are the shared functions of the 10-K path (parse_lib.html_to_text and parse_lib.ai_sentences).

Local use (no Spark):  python src/parse/shard_parse.py <shard.parquet or folder of shards> <out_dir>
The Spark job spark/parse_shards_job.py calls parse_rows() on the rows of each partition.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_lib as P

SECTION = "8-K"
INPUT_COLS = ["accession", "cik", "form", "filing_date", "year", "items", "n_bytes", "http_status", "content"]
FILING_COLS = ["accession", "cik", "form", "filing_date", "year", "items", "n_bytes", "total_chars", "n_ai_sentences", "error"]
SENT_COLS = ["accession", "section", "sentence"]
COUNT_KEYS = ["rows", "filings", "skipped_non_200", "errors", "ai_sentences", "total_chars"]


def to_bytes(content):
    """bytes, bytearray, memoryview or str (or None) to bytes. None becomes empty bytes."""
    if content is None:
        return b""
    if isinstance(content, str):
        return content.encode("utf-8", "replace")
    return bytes(content)


def _text(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ",".join(str(x) for x in v)
    return str(v)


def _int(v):
    try:
        return None if v is None or v != v else int(v)  # v != v is true for NaN
    except (TypeError, ValueError):
        return None


def parse_filing(row):
    """One row with http_status 200 -> (filing dict, list of (accession, section, sentence)). Never raises."""
    raw = to_bytes(row.get("content"))
    acc = _text(row.get("accession"))
    n_bytes = _int(row.get("n_bytes"))
    filing = {"accession": acc, "cik": _text(row.get("cik")), "form": _text(row.get("form")),
              "filing_date": _text(row.get("filing_date")), "year": _int(row.get("year")), "items": _text(row.get("items")),
              "n_bytes": len(raw) if n_bytes is None else n_bytes, "total_chars": 0, "n_ai_sentences": 0, "error": ""}
    sents = []
    try:
        if not raw.strip():
            raise ValueError("EmptyContent")
        text = P.html_to_text(raw)  # plain text and HTML both go through the shared function
        ss = P.ai_sentences(text)
        filing["total_chars"] = len(text)
        filing["n_ai_sentences"] = len(ss)
        sents = [(acc, SECTION, s) for s in ss]
    except Exception as e:
        filing["error"] = (type(e).__name__ + ": " + str(e))[:200]
    return filing, sents


def parse_rows(rows):
    """rows: iterable of dicts with the shard columns. Returns (filings, sentences, counts)."""
    filings, sentences = [], []
    counts = dict.fromkeys(COUNT_KEYS, 0)
    for row in rows:
        counts["rows"] += 1
        if _int(row.get("http_status")) != 200:
            counts["skipped_non_200"] += 1
            continue
        f, ss = parse_filing(row)
        filings.append(f)
        sentences += ss
        counts["filings"] += 1
        counts["errors"] += 1 if f["error"] else 0
        counts["ai_sentences"] += len(ss)
        counts["total_chars"] += f["total_chars"]
    return filings, sentences, counts


def read_rows(source, batch_size=100):
    """Yield row dicts of one shard. source: a path or a pyarrow Table. Content may be binary or string in the file."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    if isinstance(source, pa.Table):
        batches = source.to_batches(max_chunksize=batch_size)
    else:
        pf = pq.ParquetFile(source)
        cols = [c for c in INPUT_COLS if c in pf.schema_arrow.names]
        batches = pf.iter_batches(batch_size=batch_size, columns=cols)
    for b in batches:
        yield from b.to_pylist()


def parse_shard(source):
    """Pure function for one shard (path or pyarrow Table): (filings, sentences, counts)."""
    return parse_rows(read_rows(source))


def shard_files(path):
    """A single shard file, or every .parquet file below a folder, sorted."""
    if os.path.isdir(path):
        found = []
        for root, _, names in os.walk(path):
            found += [os.path.join(root, n) for n in names if n.endswith(".parquet")]
        return sorted(found)
    return [path]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("usage: python src/parse/shard_parse.py <shard.parquet or folder> <out_dir>")
        raise SystemExit(2)
    import pandas as pd
    print("ENV " + P.env_versions(), flush=True)
    t0 = time.time()
    files = shard_files(argv[0])
    if not files:
        print(f"no .parquet files found under {argv[0]}")
        raise SystemExit(1)
    filings, sentences, total = [], [], dict.fromkeys(COUNT_KEYS, 0)
    for f in files:
        fi, se, c = parse_shard(f)
        filings += fi
        sentences += se
        for k in COUNT_KEYS:
            total[k] += c[k]
    os.makedirs(argv[1], exist_ok=True)
    pd.DataFrame(filings, columns=FILING_COLS).to_parquet(os.path.join(argv[1], "filings.parquet"), index=False)
    pd.DataFrame(sentences, columns=SENT_COLS).to_parquet(os.path.join(argv[1], "sentences.parquet"), index=False)
    print(f"RESULT shards={len(files)} filings={total['filings']} skipped_non_200={total['skipped_non_200']} "
          f"errors={total['errors']} ai_sentences={total['ai_sentences']} total_chars={total['total_chars']} "
          f"elapsed_s={time.time() - t0:.1f}", flush=True)


if __name__ == "__main__":
    main()
