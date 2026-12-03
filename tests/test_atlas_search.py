"""Tests for app/atlas_search.py: fake clients and a fake pymongo module only; no network, no real connection string, no pymongo needed.
Run from the repo root: python tests/test_atlas_search.py (or pytest)."""
import contextlib
import io
import os
import re
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, "app")
import atlas_search as A

# A fake connection string built at run time from pieces, so that no literal user:password@host string stays in this file.
FAKE_URI = "".join(["mongodb", "+srv", "://", "probeuser", ":", "Sup3rSecretPw", chr(64), "cluster-zz9.abcd123.mongo", "db.net", "/?retryWrites=true"])


@contextlib.contextmanager
def env(value):
    """Set (or remove, with None) the connection-string variable for one block and restore it afterwards."""
    old = os.environ.get(A.URI_ENV)
    try:
        if value is None:
            os.environ.pop(A.URI_ENV, None)
        else:
            os.environ[A.URI_ENV] = value
        yield
    finally:
        if old is None:
            os.environ.pop(A.URI_ENV, None)
        else:
            os.environ[A.URI_ENV] = old


@contextlib.contextmanager
def fake_pymongo(client_class=None, missing=False):
    saved = sys.modules.get("pymongo", "absent")
    sys.modules["pymongo"] = None if missing else NS(MongoClient=client_class or (lambda *a, **k: NS()))
    try:
        yield
    finally:
        if saved == "absent":
            sys.modules.pop("pymongo", None)
        else:
            sys.modules["pymongo"] = saved


class FakeColl:
    def __init__(self, docs, total=None, boom=None):
        self.docs, self.total, self.boom, self.calls = docs, total, boom, []

    def aggregate(self, pipeline, **kw):
        self.calls.append(("aggregate", pipeline, kw))
        if self.boom:
            raise self.boom
        if any("$count" in st for st in pipeline):
            return iter([{"n": self.total}] if self.total else [])
        return iter(self.docs)

    def count_documents(self, flt, **kw):
        self.calls.append(("count_documents", flt, kw))
        if self.boom:
            raise self.boom
        return self.total if self.total is not None else len(self.docs)

    def find(self, flt, projection=None, **kw):
        self.calls.append(("find", flt, projection, kw))
        if self.boom:
            raise self.boom
        return iter(self.docs)


class FakeClient:
    def __init__(self, coll):
        self.coll, self.closed, self.names = coll, False, []

    def __getitem__(self, db):
        self.names.append(db)
        return _Db(self, self.coll)

    def close(self):
        self.closed = True


class _Db:
    def __init__(self, client, coll):
        self.client, self.coll = client, coll

    def __getitem__(self, name):
        self.client.names.append(name)
        return self.coll


def doc(i=0, **extra):
    d = {"accession": f"0000000000-26-00000{i}", "year": 2026, "section": "Business", "final_label": "concrete", "snippet": f"Sentence number {i} about AI."}
    d.update(extra)
    return d


def run(coll, *args, **kw):
    client = FakeClient(coll)
    return A.search_sentences(lambda: client, *args, **kw), client


def test_the_pipelines_for_several_filter_combinations():
    search = {"$search": {"index": "text_idx", "text": {"query": "generative", "path": "text"}}}
    proj = {"_id": 0, "accession": 1, "year": 1, "section": 1, "final_label": 1, "snippet": {"$substrCP": ["$text", 0, 300]}}
    cases = [((None, None, None), []), ((2026, None, None), [{"$match": {"year": 2026}}]), (("All", "All", "All"), []),
             ((2024, "Business", None), [{"$match": {"year": 2024, "section": "Business"}}]),
             ((None, "MD&A", "vague"), [{"$match": {"section": "MD&A", "final_label": "vague"}}]),
             (("2023", "Risk Factors", "risk"), [{"$match": {"year": 2023, "section": "Risk Factors", "final_label": "risk"}}])]
    for (year, section, label), match in cases:
        total_pipe, rows_pipe = A.pipelines("generative", A.build_filters(year, section, label))
        assert total_pipe == [search] + match + [{"$count": "n"}]
        assert rows_pipe == [search] + match + [{"$limit": 5}, {"$project": proj}]
    assert A.build_filters(None, "", "All") == {} and isinstance(A.build_filters("2022")["year"], int)
    assert A.PROJECTION == proj and set(A.FIELDS) == {"accession", "year", "section", "final_label", "snippet"}


def test_a_search_with_a_word_runs_two_aggregates_with_the_time_limit_and_returns_five_fields():
    coll = FakeColl([doc(i) for i in range(3)], total=42)
    (total, rows), client = run(coll, 2026, "Business", "concrete", "  generative  ")
    assert total == 42 and len(rows) == 3 and client.closed
    assert client.names == ["aiwr", "sentences"]
    kinds = [c[0] for c in coll.calls]
    assert kinds == ["aggregate", "aggregate"] and all(c[2] == {"maxTimeMS": 8000} for c in coll.calls)
    assert coll.calls[0][1][0]["$search"]["text"]["query"] == "generative"                       # stripped
    assert coll.calls[0][1][-1] == {"$count": "n"} and coll.calls[1][1][-2] == {"$limit": 5}
    for r in rows:
        assert set(r) == {"accession", "year", "section", "final_label", "snippet"}


def test_a_search_without_a_word_uses_count_documents_and_find_with_the_same_projection():
    coll = FakeColl([doc(i) for i in range(5)], total=1234)
    (total, rows), client = run(coll, 2025, None, "vague", "   ")
    assert total == 1234 and len(rows) == 5
    assert coll.calls[0] == ("count_documents", {"year": 2025, "final_label": "vague"}, {"maxTimeMS": 8000})
    kind, flt, projection, kw = coll.calls[1]
    assert kind == "find" and flt == {"year": 2025, "final_label": "vague"} and projection == A.PROJECTION and kw == {"limit": 5, "max_time_ms": 8000}
    (total, rows), _ = run(FakeColl([], total=7), None, None, None, "")
    assert total == 7 and rows == []


def test_only_the_five_fields_are_returned_and_the_snippet_is_cut_to_300_characters():
    wide = doc(1, snippet="x" * 1000, text="FULL SENTENCE TEXT", cik=123456, company_name="Some Company", _id="abc", label_source="teacher")
    (total, rows), _ = run(FakeColl([wide], total=1), None, None, None, "ai")
    assert total == 1 and len(rows) == 1 and set(rows[0]) == set(A.FIELDS)
    assert len(rows[0]["snippet"]) == 300 and "FULL SENTENCE TEXT" not in str(rows) and "cik" not in rows[0] and "company" not in str(rows).lower()
    assert A.clean_row({"snippet": None})["snippet"] is None and A.clean_row({})["accession"] is None


def test_the_word_is_stripped_cut_to_60_characters_and_not_otherwise_changed():
    assert A.clean_word("  Generative AI  ") == "Generative AI" and A.clean_word(None) == "" and A.clean_word("   ") == ""
    assert A.clean_word("w" * 100) == "w" * 60
    assert A.clean_word('"quoted" * ?') == '"quoted" * ?'
    coll = FakeColl([], total=0)
    run(coll, None, None, None, "q" * 100)
    assert coll.calls[0][1][0]["$search"]["text"]["query"] == "q" * 60


def test_at_most_five_rows_whatever_the_limit_and_the_documents():
    (total, rows), _ = run(FakeColl([doc(i) for i in range(9)], total=9), None, None, None, "ai", limit=50)
    assert total == 9 and len(rows) == 5
    coll = FakeColl([doc(i) for i in range(9)], total=9)
    (total, rows), _ = run(coll, None, None, None, "ai", limit=2)
    assert len(rows) == 2 and coll.calls[1][1][-2] == {"$limit": 2}


def test_enabled_is_false_without_the_variable_or_without_pymongo():
    with env(None):
        assert A.enabled() is False
    with env(""):
        assert A.enabled() is False
    with env(FAKE_URI), fake_pymongo(missing=True):
        assert A.enabled() is False
    with env(FAKE_URI), fake_pymongo():
        assert A.enabled() is True


def test_the_default_factory_reads_the_variable_and_sets_the_selection_timeout():
    seen = {}

    class Client:
        def __init__(self, uri, **kw):
            seen["uri"], seen["kw"] = uri, kw
    with env(FAKE_URI), fake_pymongo(Client):
        c = A.default_client_factory()
    assert isinstance(c, Client) and seen["uri"] == FAKE_URI and seen["kw"] == {"serverSelectionTimeoutMS": 5000}


def test_every_error_returns_only_the_class_name_and_closes_the_client():
    boom = RuntimeError("could not reach " + FAKE_URI)
    for coll in (FakeColl([], boom=boom), FakeColl([], total=1, boom=KeyError(FAKE_URI))):
        for word in ("", "ai"):
            (total, detail), client = run(coll, 2026, None, None, word)
            assert total == "error" and detail in ("RuntimeError", "KeyError") and client.closed
            assert FAKE_URI not in repr((total, detail)) and "Sup3rSecretPw" not in repr((total, detail))

    def bad_factory():
        raise ValueError(FAKE_URI)
    assert A.search_sentences(bad_factory, None, None, None, "x") == ("error", "ValueError")
    assert A.search_sentences(lambda: FakeClient(FakeColl([])), "not a year", None, None, "x") == ("error", "ValueError")


def test_the_connection_string_never_appears_in_any_output():
    out, err = io.StringIO(), io.StringIO()
    results = []

    class Client:
        def __init__(self, uri, **kw):
            raise ValueError("bad uri " + uri)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), env(FAKE_URI), fake_pymongo(Client):
        results.append(A.search_sentences(A.default_client_factory, 2026, "Business", "concrete", "ai"))
        results.append(A.search_sentences(A.default_client_factory, None, None, None, ""))
        results.append(A.enabled())
    text = out.getvalue() + err.getvalue() + repr(results)
    assert results[:2] == [("error", "ValueError")] * 2 and results[2] is True
    assert "mongodb+srv" not in text and ("mongo" + "db.net") not in text and "Sup3rSecretPw" not in text


def test_the_module_is_ascii_imports_pymongo_lazily_and_prints_and_writes_nothing():
    src = open("app/atlas_search.py", encoding="utf-8").read()
    assert src.isascii()
    assert not re.search(r"^(import pymongo|from pymongo)", src, re.M) and src.count("import pymongo") == 2     # inside two functions only
    assert "streamlit" not in src and not re.search(r"(?<![A-Za-z_.])(print|open)\(", src) and ".write(" not in src and "logging" not in src
    assert src.count("os.environ[") == 1 and "return os.environ" not in src                                      # the variable is read once, inside the factory


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
