"""Tests for src/serve/atlas_probe.py: synthetic parquet and cache files, a mocked client, no network, never the real data.
Run from the repo root: python tests/test_atlas_probe.py (or pytest)."""
import hashlib
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/serve")
sys.path.insert(0, "src/classify")
import numpy as np
import pandas as pd

import atlas_probe as P

URI = "mongodb+srv://probeuser:Sup3rSecretPw@cluster-zz9.abcd123.mongodb.net/?retryWrites=true"
N, CH, DIM = 2300, 1000, 8      # 3 chunks, the last one short


def world(chunk_ok=True):
    d = tempfile.mkdtemp()
    recs, texts = [], {}
    for i in range(N):
        year = 2022 + i % 5
        acc, sec, text = f"0000000{i % 400:03d}-{year % 100}-000001", ("Business", "Risk Factors", "MD&A")[i % 3], f"synthetic sentence number {i} about artificial intelligence"
        recs.append({"sid": P.sentence_id(acc, sec, text), "year": year, "section": sec, "accession": acc, "final_label": ("concrete", "vague", "risk")[i % 3]})
        texts.setdefault(year, []).append({"accession": acc, "section": sec, "sentence": text})
    routed = pd.DataFrame(recs).drop_duplicates("sid").reset_index(drop=True)
    assert len(routed) == N
    rp = os.path.join(d, "routed.parquet"); routed.to_parquet(rp, index=False)
    root = os.path.join(d, "parse")
    for y, rows in texts.items():
        os.makedirs(os.path.join(root, str(y)))
        pd.DataFrame(rows).to_parquet(os.path.join(root, str(y), "sentences.parquet"), index=False)
    # the routed file is ordered by year in the real data; the probe maps by position, so any fixed order works here
    rng = np.random.default_rng(1)
    emb = rng.normal(size=(N, DIM)).astype(np.float32)
    cache = os.path.join(d, "emb_cache"); os.makedirs(os.path.join(cache, "modelkey"))
    if chunk_ok:
        sids = list(routed["sid"])
        for k in range(0, N, CH):
            name = hashlib.sha256("\n".join(sids[k:k + CH]).encode()).hexdigest()[:24] + ".npy"
            np.save(os.path.join(cache, "modelkey", name), emb[k:k + CH])
    fp = os.path.join(d, "filings.parquet")
    pd.DataFrame({"accession": routed["accession"].unique(), "cik": np.arange(routed["accession"].nunique()) + 1000}).to_parquet(fp, index=False)
    return dict(d=d, routed=routed, rp=rp, root=root, cache=cache, fp=fp, emb=emb)


def patch(w):
    w["paths"] = dict(routed_path=w["rp"], parse_root=w["root"], cache_root=w["cache"], filings=w["fp"])


class FakeColl:
    def __init__(self, db, name): self.db, self.name, self.docs, self.indexes, self.polls, self.calls, self.fail_insert = db, name, [], [], 0, [], False
    def insert_many(self, docs, ordered=True):
        if self.fail_insert:
            raise FakeWriteError()
        self.docs += docs
    def create_search_index(self, model): self.indexes.append(model)
    def list_search_indexes(self, name):
        self.polls += 1
        return [{"name": name, "queryable": self.polls >= 2, "status": "READY" if self.polls >= 2 else "PENDING"}]
    def aggregate(self, pipeline):
        self.calls.append(pipeline)
        return [{"sid": d["sid"]} for d in self.docs[:10]]
    def drop(self): self.db.colls.pop(self.name, None)


class FakeWriteError(Exception):
    code = 8000
    details = {"codeName": "AtlasError", "writeErrors": [{}, {}], "nInserted": 0}


class FakeDB:
    def __init__(self): self.colls = {}
    def __getitem__(self, name): return self.colls.setdefault(name, FakeColl(self, name))
    def list_collection_names(self): return [k for k, c in self.colls.items() if c.docs or c.indexes or getattr(c, "created", False)]
    def command(self, cmd, name):
        c = self.colls[name]
        size = sum(len(str(d)) for d in c.docs)
        return {"count": len(c.docs), "size": size, "avgObjSize": size / max(1, len(c.docs)), "storageSize": size * 2, "totalIndexSize": 4096}


class FakeClient:
    def __init__(self): self.dbs = {}
    def __getitem__(self, name): return self.dbs.setdefault(name, FakeDB())


def capture():
    buf = io.StringIO()
    return buf, (lambda m: print(m, file=buf))


def test_the_sentence_id_rule_equals_the_teacher_sample_rule():
    import teacher_sample as TS
    assert P.sentence_id("0000001-22-000001", "Business", "AI text.") == TS.sentence_id("0000001-22-000001", "Business", "AI text.")


def test_dry_run_prints_counts_only_and_needs_no_uri():
    w = world(); patch(w)
    os.environ.pop(P.URI_ENV, None)
    buf, log = capture()
    assert P.main(["--dry-run"], log=log, paths=w["paths"]) == 0 and P.main([], log=log, paths=w["paths"]) == 0
    out = buf.getvalue()
    assert f"sentences in routed.parquet: {N}" in out and "median sentence length" in out and f"dimension {DIM}, dtype float32" in out
    assert "estimated documents without vectors" in out and "estimated vectors as float32: 32 bytes each" in out and "not set" in out
    lens = P.sentence_lengths(w["root"])
    assert f"median sentence length {np.median(lens):.0f} characters" in out
    assert "synthetic sentence" not in out


def test_the_uri_never_appears_in_any_output_and_a_missing_uri_stops():
    w = world(); patch(w)
    os.environ.pop(P.URI_ENV, None)
    buf, log = capture()
    assert P.main(["--run"], client_factory=lambda u: 1 / 0, log=log, paths=w["paths"]) == 1 and "MONGODB_URI is not set" in buf.getvalue()
    os.environ[P.URI_ENV] = URI
    try:
        buf, log = capture()
        P.main(["--dry-run"], log=log, paths=w["paths"])
        c = FakeClient()
        assert P.main(["--run", "--n", "50"], client_factory=lambda u: c, log=log, paths=w["paths"]) == 0
        def boom(u): raise RuntimeError(f"cannot connect to {u} host cluster-zz9.abcd123.mongodb.net user probeuser")
        assert P.main(["--run", "--n", "50"], client_factory=boom, log=log, paths=w["paths"]) == 1
        out = buf.getvalue()
        for s in ("Sup3rSecretPw", "probeuser", "cluster-zz9", "abcd123", "mongodb+srv"):
            assert s not in out, s
        assert "STOP: RuntimeError" in out
        assert P.scrub(f"x {URI} y", URI) == "x <redacted> y" and P.scrub("plain", "") == "plain"
    finally:
        os.environ.pop(P.URI_ENV, None)


def test_run_inserts_n_random_documents_with_the_registered_seed_and_fields():
    w = world(); patch(w)
    c = FakeClient(); buf, log = capture()
    r = P.run_text(c, 100, uri=URI, log=log, routed_path=w['rp'], parse_root=w['root'], filings=w['fp'], clock=iter(range(0, 1000, 3)).__next__, sleep=lambda s: None)
    coll = c["aiwr_probe"][P.COLL_TEXT]
    assert r["inserted"] == 100 and len(coll.docs) == 100
    rows = np.sort(np.random.default_rng(20261125).choice(N, size=100, replace=False))
    assert [d["sid"] for d in coll.docs] == list(w["routed"]["sid"].iloc[rows])
    d0 = coll.docs[0]
    assert set(d0) == {"sid", "accession", "cik", "year", "section", "final_label", "text"} and isinstance(d0["cik"], str) and isinstance(d0["year"], int)
    assert d0["text"].startswith("synthetic sentence number")
    assert len(coll.indexes) == 1 and coll.indexes[0].document["name"] == P.TEXT_INDEX
    assert coll.indexes[0].document["definition"]["mappings"]["fields"]["text"]["type"] == "string"
    assert len(coll.calls) == 3 and all("$search" in p[0] for p in coll.calls)
    out = buf.getvalue()
    assert "text query 1 of 3: 10 results" in out and "build time" in out and "after insert" in out and "average document" in out
    assert "error counts: insert 0, index 0, query 0" in out and "synthetic sentence" not in out
    assert "not reported by the server statistics" in out


def test_run_refuses_an_existing_collection_and_counts_free_tier_errors():
    w = world(); patch(w)
    c = FakeClient(); c["aiwr_probe"][P.COLL_TEXT].docs.append({"sid": "x"})
    try:
        P.run_text(c, 10, uri=URI, log=lambda m: None, routed_path=w['rp'], parse_root=w['root'], filings=w['fp'])
    except P.StopRun as e:
        assert "already exists" in str(e)
    else:
        raise AssertionError("must refuse")
    assert len(c["aiwr_probe"][P.COLL_TEXT].docs) == 1
    c2 = FakeClient(); c2["aiwr_probe"][P.COLL_TEXT].fail_insert = True
    buf, log = capture()
    r = P.run_text(c2, 10, uri=URI, log=log, sleep=lambda s: None, routed_path=w['rp'], parse_root=w['root'], filings=w['fp'])
    assert r["inserted"] == 0 and r["errors"]["insert"] == 2 and not c2["aiwr_probe"][P.COLL_TEXT].indexes
    assert "AtlasError" in buf.getvalue() and "error counts: insert 2, index 0, query 0" in buf.getvalue()


def test_embeddings_map_back_to_the_sentence_ids():
    w = world(); patch(w)
    rows = np.array([0, 5, 999, 1000, 1999, 2000, 2299])
    got = P.embeddings_for(rows, w["routed"], w["cache"], chunk=CH)
    assert got.shape == (7, DIM) and got.dtype == np.float32 and np.array_equal(got, w["emb"][rows])
    assert P.first_chunk_info(w["routed"], w["cache"]) == (DIM, "float32", 1000)


def test_a_cache_that_cannot_be_mapped_stops():
    w = world(chunk_ok=False); patch(w)
    for f in (lambda: P.first_chunk_info(w["routed"], w["cache"]), lambda: P.embeddings_for(np.array([1]), w["routed"], w["cache"]),
              lambda: P.dry_run(w["rp"], w["root"], w["cache"], w["fp"], log=lambda m: None)):
        try:
            f()
        except P.StopRun as e:
            assert "cannot be mapped back to the sentence ids" in str(e) or "can be mapped back" in str(e), str(e)
        else:
            raise AssertionError("must stop")


def test_run_vectors_uses_binary_vectors_the_same_sentences_and_a_vector_index():
    w = world(); patch(w)
    c = FakeClient(); buf, log = capture()
    r = P.run_vectors(c, 100, uri=URI, log=log, sleep=lambda s: None, routed_path=w['rp'], cache_root=w['cache'])
    coll = c["aiwr_probe"][P.COLL_VEC]
    rows = np.sort(np.random.default_rng(20261125).choice(N, size=100, replace=False))
    assert r["format"] == "binary float32" and [d["sid"] for d in coll.docs] == list(w["routed"]["sid"].iloc[rows])
    from bson.binary import Binary, BinaryVectorDtype
    v = coll.docs[0]["embedding"]
    assert isinstance(v, Binary) and np.allclose(v.as_vector().data, w["emb"][rows[0]])
    ix = coll.indexes[0].document
    assert ix["type"] == "vectorSearch" and ix["definition"]["fields"][0]["numDimensions"] == DIM
    assert len(coll.calls) == 3 and all("$vectorSearch" in p[0] for p in coll.calls)
    out = buf.getvalue()
    assert "vector format: binary float32" in out and "storage per vector" in out and "nearest-neighbour query 3 of 3: 10 results" in out


def test_binary_format_unavailable_falls_back_and_is_reported():
    w = world(); patch(w)
    c = FakeClient(); buf, log = capture()
    def nobin(v): raise ImportError("no binary vectors")
    r = P.run_vectors(c, 20, uri=URI, log=log, sleep=lambda s: None, to_binary=nobin, routed_path=w['rp'], cache_root=w['cache'])
    assert "binary vector format unavailable: ImportError" in buf.getvalue() and r["format"].startswith("plain float array")
    assert isinstance(c["aiwr_probe"][P.COLL_VEC].docs[0]["embedding"], list)


def test_cleanup_needs_the_database_name_as_confirmation():
    c = FakeClient(); db = c["aiwr_probe"]; db[P.COLL_TEXT].docs.append({"sid": "x"}); db[P.COLL_VEC].docs.append({"sid": "x"})
    buf, log = capture()
    assert P.cleanup(c, confirm=lambda q: "yes", log=log) == [] and set(db.list_collection_names()) == {P.COLL_TEXT, P.COLL_VEC}
    assert P.cleanup(c, confirm=lambda q: "aiwr_probe", log=log) == [P.COLL_TEXT, P.COLL_VEC] and db.list_collection_names() == []
    assert P.DB_NAME == "aiwr_probe"


def test_the_script_has_no_option_to_force_and_no_real_network_in_tests():
    try:
        P.main(["--force"], log=lambda m: None)
    except SystemExit as e:
        assert e.code == 2
    else:
        raise AssertionError("unknown option must be refused")
    src = open("src/serve/atlas_probe.py").read()
    assert "print(uri" not in src and "log(uri" not in src and "mongodb+srv" not in src.replace("mongodb+srv://", "")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
