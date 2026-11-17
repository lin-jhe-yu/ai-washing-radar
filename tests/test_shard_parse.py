"""Tests for src/parse/shard_parse.py on synthetic shards (no network, no real shard needed).
Run from the repo root: python tests/test_shard_parse.py (or pytest)."""
import contextlib
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/parse")
sys.path.insert(0, "tests")
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import parse_lib as P
import shard_parse as S
import test_parse_lib as TP

AI_HTML = ("<html><body><p>Item 2.02 Results of Operations.</p><p>During the quarter we launched a machine learning model "
           "that detects payment fraud for our merchants in real time.</p><p>Nothing else to report today for investors.</p>"
           "</body></html>")
AI_TEXT = ("FORM 8-K\nWe announced a partnership to deploy artificial intelligence tools across\nour customer support teams this year.\n"
           "The weather was fine.\n")
AI_SENT_HTML = "During the quarter we launched a machine learning model that detects payment fraud for our merchants in real time."
# Known limit of the shared parser for plain text (the 10-K path has the same gap, not fixed here): source newlines become
# spaces, so the heading line "FORM 8-K" is glued to the first sentence. The text does not crash and the sentence is found.
AI_SENT_TEXT = "FORM 8-K We announced a partnership to deploy artificial intelligence tools across our customer support teams this year."


def row(acc, status=200, content=b"", **kw):
    r = {"accession": acc, "cik": "123", "form": "8-K", "filing_date": "2025-03-01", "report_date": "2025-02-28", "year": 2025,
         "items": "2.02,9.01", "primary_document": "a.htm", "http_status": status, "n_bytes": len(content) if content is not None and not isinstance(content, memoryview) else 0, "content": content}
    r.update(kw)
    return r


def synthetic_table(string_content=False):
    rows = [row("0000000001-25-000001", content=AI_HTML.encode()),                       # HTML, bytes
            row("0000000002-25-000002", content=AI_TEXT.encode()),                       # plain text, bytes
            row("0000000003-25-000003", status=404, content=b""),                        # non-200, skipped
            row("0000000004-25-000004", content=b"", n_bytes=0),                         # empty content, error
            row("0000000005-25-000005", content=b"<html><body><p>No keywords here at all, only ordinary words for the test.</p></body></html>")]
    if string_content:
        for r in rows:
            r["content"] = r["content"].decode("utf-8")
        return pa.Table.from_pylist(rows, schema=pa.schema([("accession", pa.string()), ("cik", pa.string()), ("form", pa.string()),
            ("filing_date", pa.string()), ("report_date", pa.string()), ("year", pa.int64()), ("items", pa.string()),
            ("primary_document", pa.string()), ("http_status", pa.int64()), ("n_bytes", pa.int64()), ("content", pa.string())]))
    return pa.Table.from_pylist(rows, schema=pa.schema([("accession", pa.string()), ("cik", pa.string()), ("form", pa.string()),
        ("filing_date", pa.string()), ("report_date", pa.string()), ("year", pa.int64()), ("items", pa.string()),
        ("primary_document", pa.string()), ("http_status", pa.int64()), ("n_bytes", pa.int64()), ("content", pa.binary())]))


def check_synthetic(filings, sents, counts):
    assert counts == {"rows": 5, "filings": 4, "skipped_non_200": 1, "errors": 1, "ai_sentences": 2,
                      "total_chars": sum(f["total_chars"] for f in filings)}
    by = {f["accession"]: f for f in filings}
    assert set(by) == {"0000000001-25-000001", "0000000002-25-000002", "0000000004-25-000004", "0000000005-25-000005"}
    assert "0000000003-25-000003" not in by  # the 404 row is skipped
    assert by["0000000001-25-000001"]["n_ai_sentences"] == 1 and by["0000000001-25-000001"]["error"] == ""
    assert by["0000000002-25-000002"]["n_ai_sentences"] == 1 and by["0000000002-25-000002"]["error"] == ""
    assert by["0000000004-25-000004"]["error"].startswith("ValueError: EmptyContent") and by["0000000004-25-000004"]["total_chars"] == 0
    assert by["0000000005-25-000005"]["n_ai_sentences"] == 0 and by["0000000005-25-000005"]["error"] == ""
    assert sorted(s[2] for s in sents) == sorted([AI_SENT_HTML, AI_SENT_TEXT])
    assert all(s[1] == "8-K" for s in sents)
    f = by["0000000001-25-000001"]
    assert (f["cik"], f["form"], f["filing_date"], f["year"], f["items"]) == ("123", "8-K", "2025-03-01", 2025, "2.02,9.01")


def test_counts_and_rows_for_binary_content():
    check_synthetic(*S.parse_shard(synthetic_table()))


def test_string_content_gives_the_same_result():
    check_synthetic(*S.parse_shard(synthetic_table(string_content=True)))


def test_reading_a_shard_file_from_disk():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "shard-00000.parquet")
        pq.write_table(synthetic_table(), path)
        check_synthetic(*S.parse_shard(path))


def test_same_text_extraction_as_the_ten_k_path():
    f, ss = S.parse_filing(row("a", content=AI_HTML.encode()))
    text = P.html_to_text(AI_HTML.encode())
    assert f["total_chars"] == len(text) and [s[2] for s in ss] == P.ai_sentences(text)


def test_parse_failure_is_recorded_not_raised():
    original = P.html_to_text
    def boom(raw):
        raise RuntimeError("boom " + "x" * 400)
    P.html_to_text = boom
    try:
        f, ss = S.parse_filing(row("a", content=b"<p>anything</p>"))
    finally:
        P.html_to_text = original
    assert f["error"].startswith("RuntimeError: boom") and len(f["error"]) <= 200 and ss == [] and f["n_ai_sentences"] == 0


def test_odd_values_do_not_crash():
    rows = [row("a", content=None), row("b", content=bytearray(AI_HTML.encode())), row("c", content=memoryview(AI_HTML.encode())),
            row("d", status=None, content=b"x"), row("e", content="   \n  "), row("f", content=b"\x00\x01 plain bytes"),
            row("g", content=AI_TEXT.encode(), n_bytes=None, year=None, items=["2.02", "9.01"])]
    filings, sents, counts = S.parse_rows(rows)
    by = {f["accession"]: f for f in filings}
    assert counts["rows"] == 7 and counts["skipped_non_200"] == 1 and counts["filings"] == 6
    assert by["a"]["error"].startswith("ValueError: EmptyContent") and by["e"]["error"].startswith("ValueError: EmptyContent")
    assert by["b"]["n_ai_sentences"] == 1 and by["c"]["n_ai_sentences"] == 1
    assert by["g"]["n_bytes"] == len(AI_TEXT.encode()) and by["g"]["year"] is None and by["g"]["items"] == "2.02,9.01"


def test_local_wrapper_writes_parquet_and_prints_result_line():
    with tempfile.TemporaryDirectory() as d:
        shards = os.path.join(d, "shards", "phase2")
        os.makedirs(shards)
        pq.write_table(synthetic_table(), os.path.join(shards, "shard-00000.parquet"))
        pq.write_table(synthetic_table(string_content=True), os.path.join(shards, "shard-00001.parquet"))
        out = os.path.join(d, "out")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            S.main([os.path.join(d, "shards"), out])
        line = buf.getvalue().strip().splitlines()[-1]
        assert line.startswith("RESULT shards=2 filings=8 skipped_non_200=2 errors=2 ai_sentences=4 total_chars=")
        filings = pd.read_parquet(os.path.join(out, "filings.parquet"))
        sents = pd.read_parquet(os.path.join(out, "sentences.parquet"))
        assert list(filings.columns) == S.FILING_COLS and list(sents.columns) == S.SENT_COLS
        assert len(filings) == 8 and len(sents) == 4 and set(sents["section"]) == {"8-K"}


def test_existing_parser_regression_tests_still_pass_unchanged():
    tests = [v for k, v in sorted(vars(TP).items()) if k.startswith("test_")]
    assert len(tests) >= 7
    for t in tests:
        t()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
