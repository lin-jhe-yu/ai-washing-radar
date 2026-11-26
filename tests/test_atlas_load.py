"""Tests for src/serve/atlas_load.py: synthetic parquet files, a mocked client, no network, never the real data.
Run from the repo root: python tests/test_atlas_load.py (or pytest)."""
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/serve")
import numpy as np
import pandas as pd

import atlas_load as L
import atlas_probe as P

URI = "mongodb+srv://loaduser:Sup3rSecretPw@cluster-qq7.wxyz456.mongodb.net/?retryWrites=true"
N = 25


def world(dup=False, drop_text=False):
    d = tempfile.mkdtemp()
    recs, texts = [], {}
    for i in range(N):
        year = 2022 + i % 5
        acc, sec, text = f"0000000{i % 6:03d}-{year % 100}-000001", ("Business", "Risk Factors", "MD&A")[i % 3], f"synthetic sentence {i} about artificial intelligence"
        recs.append({"sid": P.sentence_id(acc, sec, text), "year": year, "section": sec, "accession": acc, "final_label": ("concrete", "vague", "risk")[i % 3],
                     "label_source": ("student", "teacher")[i % 2]})
        texts.setdefault(year, []).append({"accession": acc, "section": sec, "sentence": text})
    routed = pd.DataFrame(recs).drop_duplicates("sid").reset_index(drop=True)
    assert len(routed) == N
    if dup:
        routed = pd.concat([routed, routed.iloc[:2]], ignore_index=True)
    rp = os.path.join(d, "routed.parquet"); routed.to_parquet(rp, index=False)
    root = os.path.join(d, "parse")
    for y, rows in texts.items():
        if drop_text and y == 2022:
            rows = rows[1:]
        os.makedirs(os.path.join(root, str(y)))
        pd.DataFrame(rows).to_parquet(os.path.join(root, str(y), "sentences.parquet"), index=False)
    accs = list(routed["accession"].unique())
    # a joint filing: the accession of the first row appears with two ciks; the smallest is the one that must be used
    fl = pd.DataFrame({"accession": accs + [accs[0]], "cik": [1000 + i for i in range(len(accs))] + [500]})
    fp = os.path.join(d, "filings.parquet"); fl.to_parquet(fp, index=False)
    cy = pd.DataFrame({"accession": accs, "cik": [1000 + i for i in range(len(accs))], "filing_year": 2022, "fiscal_period_end": "2021-12-31", "has_ai": True,
                       "c": 1, "n": 2, "rd": [np.nan if i == 0 else 1.5 for i in range(len(accs))], "gap": [np.nan] + [0.25] * (len(accs) - 1), "rd_tag": [None] + ["RD"] * (len(accs) - 1)})
    cp = os.path.join(d, "company_year.parquet"); cy.to_parquet(cp, index=False)
    return dict(d=d, routed=routed, paths=dict(routed_path=rp, parse_root=root, filings=fp, company_year=cp), cy=cy)


class FakeColl:
    def __init__(self, db, name): self.db, self.name, self.docs, self.indexes, self.search, self.fail = db, name, [], [], [], False
    def insert_many(self, docs, ordered=True):
        if self.fail: raise FakeWriteError()
        self.docs += docs
    def find(self, filt, proj=None): return [{k: d[k] for k in proj if k != "_id" and proj[k]} for d in self.docs]
    def create_index(self, spec): self.indexes.append(spec); return "idx_" + str(len(self.indexes))
    def create_search_index(self, model): self.search.append(model)
    def list_search_indexes(self, name): return [{"name": name, "queryable": True}] if self.search else []
    def drop(self): self.db.colls.pop(self.name, None)


class FakeWriteError(Exception):
    code = 8000
    details = {"codeName": "AtlasError", "writeErrors": [{}], "nInserted": 0}


class FakeDB:
    def __init__(self, bytes_per_doc=100): self.colls, self.bpd = {}, bytes_per_doc
    def __getitem__(self, name): return self.colls.setdefault(name, FakeColl(self, name))
    def list_collection_names(self): return [k for k, c in self.colls.items() if c.docs]
    def command(self, cmd, name):
        if name not in self.colls: raise KeyError(name)
        n = len(self.colls[name].docs)
        return {"count": n, "size": n * self.bpd, "storageSize": n * self.bpd // 2}


class FakeClient:
    def __init__(self, bpd=100): self.dbs, self.bpd = {}, bpd
    def __getitem__(self, name): return self.dbs.setdefault(name, FakeDB(self.bpd))


def prep(w):
    q = w["paths"]
    return L.prepare_sentences(q["routed_path"], q["parse_root"], q["filings"])


def capture():
    buf = io.StringIO()
    return buf, (lambda m: print(m, file=buf))


def test_dry_run_prints_counts_and_sizes_only_and_needs_no_uri():
    w = world(); os.environ.pop(P.URI_ENV, None)
    buf, log = capture()
    assert L.main(["--dry-run"], log=log, paths=w["paths"]) == 0 and L.main([], log=log, paths=w["paths"]) == 0
    out = buf.getvalue()
    assert f"aiwr.sentences: {N} documents" in out and "aiwr.company_year: 25 documents, 10 fields each" in out and "not set" in out
    assert "estimated data size" in out and "397 bytes per document" in out and "by year: 2022" in out and "by section:" in out and "batches of 10000: 1" in out
    assert "synthetic sentence" not in out and "Sup3rSecretPw" not in out


def test_sids_not_unique_or_a_missing_text_stop_with_counts():
    for kw, msg in ((dict(dup=True), "sids are not unique: 27 rows, 25 distinct sids, 2 repeated"), (dict(drop_text=True), "of 25 sentences have no text in the parse files")):
        w = world(**kw)
        buf, log = capture()
        assert L.main(["--dry-run"], log=log, paths=w["paths"]) == 1 and msg in buf.getvalue(), (kw, buf.getvalue())
        c = FakeClient()
        try:
            L.run(c, uri=URI, log=lambda m: None, **w["paths"])
        except L.StopRun as e:
            assert msg in str(e)
        else:
            raise AssertionError("must stop")
        assert not c["aiwr"].colls or all(not x.docs for x in c["aiwr"].colls.values())              # nothing was inserted


def test_documents_have_the_registered_fields_and_the_smallest_cik():
    w = world()
    f = prep(w)
    docs = L.sentence_docs(f)
    assert len(docs) == N and set(docs[0]) == {"sid", "accession", "cik", "year", "section", "final_label", "label_source", "text"} and "embedding" not in docs[0]
    first_acc = w["routed"]["accession"].iloc[0]
    assert all(d["cik"] == 500 for d in docs if d["accession"] == first_acc) and isinstance(docs[0]["cik"], int)
    assert docs[0]["text"].startswith("synthetic sentence") and docs[0]["label_source"] in ("student", "teacher")
    cy = L.company_year_docs(w["paths"]["company_year"])
    assert len(cy) == 25 and set(cy[0]) == set(w["cy"].columns) and cy[0]["rd"] is None and cy[0]["gap"] is None and cy[0]["rd_tag"] is None
    assert cy[1]["rd"] == 1.5 and type(cy[1]["cik"]) is int and type(cy[1]["has_ai"]) is bool and not any(c.startswith("event") for c in cy[0])


def test_run_loads_in_batches_prints_statistics_and_creates_the_indexes():
    w = world(); L.BATCH, old = 10, L.BATCH
    try:
        c = FakeClient(); buf, log = capture()
        out = L.run(c, uri=URI, log=log, clock=iter(range(0, 10000, 2)).__next__, sleep=lambda s: None, **w["paths"])
    finally:
        L.BATCH = old
    db = c["aiwr"]
    assert len(db["sentences"].docs) == N and len(db["company_year"].docs) == 25 and out["sentences"]["inserted"] == N
    o = buf.getvalue()
    assert "sentences: batch 1: 10 of 25 inserted" in o and "sentences: batch 3: 25 of 25 inserted" in o and "server data size" in o and "storage" in o
    assert db["sentences"].indexes == ["accession", [("cik", 1), ("year", 1)], "section"]
    assert len(db["sentences"].search) == 1 and db["sentences"].search[0].document["name"] == "text_idx"
    assert db["sentences"].search[0].document["definition"]["mappings"]["fields"]["text"]["type"] == "string"
    assert "error counts: insert 0, index 0" in o and "load finished" in o and "synthetic sentence" not in o
    assert "aiwr_probe" not in o and L.DB_NAME == "aiwr" and set(c.dbs) == {"aiwr"}


def test_max_mb_stops_the_load_without_indexes_and_says_how_to_continue():
    w = world(); L.BATCH, old = 10, L.BATCH
    try:
        c = FakeClient(bpd=400_000)                      # 10 documents are about 3.8 MB
        buf, log = capture()
        out = L.run(c, max_mb=5, uri=URI, log=log, sleep=lambda s: None, **w["paths"])
    finally:
        L.BATCH = old
    db = c["aiwr"]
    o = buf.getvalue()
    assert "passed --max-mb 5" in o and "no index was created" in o and "--resume" in o
    assert out["company_year"]["stopped"] == "max-mb" and "sentences" not in out and not db["company_year"].indexes
    assert len(db["company_year"].docs) == 20 and len(db["sentences"].docs) == 0   # two batches of 10 reach 7.6 MB


def test_refuses_existing_collections_and_resume_skips_existing_sids():
    w = world()
    c = FakeClient(); c["aiwr"]["sentences"].docs.append({"sid": "x"})
    try:
        L.run(c, uri=URI, log=lambda m: None, **w["paths"])
    except L.StopRun as e:
        assert "already exist" in str(e) and "--resume" in str(e)
    else:
        raise AssertionError("must refuse")
    assert len(c["aiwr"]["sentences"].docs) == 1
    c2 = FakeClient(); first = L.sentence_docs(prep(w))[:7]
    c2["aiwr"]["sentences"].docs += first
    cy = L.company_year_docs(w["paths"]["company_year"]); c2["aiwr"]["company_year"].docs += cy[:2]
    buf, log = capture()
    out = L.run(c2, resume=True, uri=URI, log=log, sleep=lambda s: None, **w["paths"])
    sids = [d["sid"] for d in c2["aiwr"]["sentences"].docs]
    assert len(sids) == N and len(set(sids)) == N and out["sentences"]["skipped"] == 7 and out["sentences"]["inserted"] == N - 7
    assert len(c2["aiwr"]["company_year"].docs) == 25 and out["company_year"]["skipped"] == 2
    assert "--resume skips 7 documents already present (by sid)" in buf.getvalue()


def test_an_insert_error_stops_without_indexes_and_reports_class_and_code_only():
    w = world(); c = FakeClient(); c["aiwr"]["company_year"].fail = True
    buf, log = capture()
    out = L.run(c, uri=URI, log=log, sleep=lambda s: None, **w["paths"])
    o = buf.getvalue()
    assert out["company_year"]["stopped"] == "insert error" and "AtlasError" in o and "error counts: insert 1" in o and "no index was created" in o


def test_the_uri_never_appears_in_any_output_and_a_missing_uri_stops():
    w = world(); os.environ.pop(P.URI_ENV, None)
    buf, log = capture()
    assert L.main(["--run"], client_factory=lambda u: 1 / 0, log=log, paths=w["paths"]) == 1 and "MONGODB_URI is not set" in buf.getvalue()
    os.environ[P.URI_ENV] = URI
    try:
        buf, log = capture()
        L.main(["--dry-run"], log=log, paths=w["paths"])
        assert L.main(["--run"], client_factory=lambda u: FakeClient(), log=log, paths=w["paths"]) == 0
        def boom(u): raise RuntimeError(f"cannot connect to {u} host cluster-qq7.wxyz456.mongodb.net user loaduser")
        assert L.main(["--run"], client_factory=boom, log=log, paths=w["paths"]) == 1
        o = buf.getvalue()
        for s in ("Sup3rSecretPw", "loaduser", "cluster-qq7", "wxyz456", "mongodb+srv"):
            assert s not in o, s
        assert "STOP: RuntimeError" in o
    finally:
        os.environ.pop(P.URI_ENV, None)


def test_cleanup_needs_aiwr_typed_and_options_are_checked():
    c = FakeClient(); db = c["aiwr"]; db["sentences"].docs.append({"sid": "x"}); db["company_year"].docs.append({"accession": "a"})
    buf, log = capture()
    assert L.cleanup(c, confirm=lambda q: "aiwr_probe", log=log) == [] and set(db.list_collection_names()) == {"sentences", "company_year"}
    assert L.cleanup(c, confirm=lambda q: "aiwr", log=log) == ["sentences", "company_year"] and db.list_collection_names() == []
    buf, log = capture()
    assert L.main(["--resume"], log=log) == 1 and "only works with --run" in buf.getvalue()
    try:
        L.main(["--force"], log=lambda m: None)
    except SystemExit as e:
        assert e.code == 2
    else:
        raise AssertionError("unknown option must be refused")
    src = open("src/serve/atlas_load.py").read()
    assert "print(uri" not in src and "log(uri" not in src and "to_parquet" not in src


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
