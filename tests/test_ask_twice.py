"""Tests for src/analysis/ask_twice.py with synthetic data only (a small Parquet folder, a fake Mongo client, no network, never touches data/).
The Spark tests are skipped with a message when pyspark or Java is missing. Run from the repo root: python tests/test_ask_twice.py (or pytest)."""
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import pandas as pd

import ask_twice as A

FAKE_URI = "mongodb+srv://user:Sup3rSecret@fakehost/db"


def cells_ok():
    """15 cells that equal the recorded totals (by year and by section)."""
    c = {}
    for y, want in A.EXPECTED_YEAR.items():
        c[(y, "Business")] = 0
        c[(y, "MD&A")] = 0
        c[(y, "Risk Factors")] = want
    # move sentences to Business and MD&A so that the section totals match as well
    b, m = A.EXPECTED_SECTION["Business"], A.EXPECTED_SECTION["MD&A"]
    for y in A.YEARS:
        take_b = b if y == 2026 else 0
        take_m = m if y == 2026 else 0
        c[(y, "Business")] += take_b
        c[(y, "MD&A")] += take_m
        c[(y, "Risk Factors")] -= take_b + take_m
    return c


class FakeColl:
    def __init__(self, cells):
        self.cells, self.pipeline = cells, None

    def aggregate(self, pipeline):
        self.pipeline = pipeline
        return [{"_id": {"year": y, "section": s}, "n": n} for (y, s), n in self.cells.items()]


class FakeClient:
    def __init__(self, cells):
        self.coll = FakeColl(cells)

    def __getitem__(self, db):
        assert db == "aiwr"
        outer = self

        class Db:
            def __getitem__(self, name):
                assert name == "sentences"
                return outer.coll
        return Db()


def spark_stub(cells):
    return lambda: (dict(cells), {"elapsed_s": 1.5, "pyspark": "x.y", "java": "openjdk stub"})


def run_main(argv, cells_spark, cells_mongo, out, env=None):
    lines = []
    code = A.main(argv, env={A.READ_ENV: FAKE_URI, A.WRITE_ENV: FAKE_URI} if env is None else env, log=lines.append, out=out,
                  spark_fn=spark_stub(cells_spark), client_fn=lambda e: FakeClient(cells_mongo))
    return code, "\n".join(lines)


def tmp():
    return tempfile.mkdtemp()


def test_expected_constants_are_consistent():
    assert sum(A.EXPECTED_YEAR.values()) == A.EXPECTED_TOTAL == sum(A.EXPECTED_SECTION.values()) == 145414
    c = cells_ok()
    assert A.compare(c, c) == []


def test_pass_writes_the_result_once_and_refuses_a_second_time():
    d = tmp()
    out = os.path.join(d, "ask_it_twice.md")
    c = cells_ok()
    code, text = run_main([], c, c, out)
    assert code == 0 and "ASK IT TWICE PASS" in text
    body = open(out).read()
    assert "## Limits" in body and "SELECT year, section" in body and "$group" in body and "145,414" in body
    assert FAKE_URI not in body and "Sup3rSecret" not in body
    before = open(out).read()
    code, text = run_main([], c, c, out)
    assert code == 1 and "already exists" in text and open(out).read() == before
    shutil.rmtree(d)


def test_existing_output_stops_before_any_side_runs():
    d = tmp()
    out = os.path.join(d, "x.md")
    open(out, "w").write("keep")
    called = []
    code = A.main([], env={A.READ_ENV: FAKE_URI}, log=lambda m: None, out=out, spark_fn=lambda: called.append(1), client_fn=lambda e: called.append(2))
    assert code == 1 and not called and open(out).read() == "keep"
    shutil.rmtree(d)


def test_mismatch_exits_non_zero_prints_the_cells_and_writes_nothing():
    d = tmp()
    out = os.path.join(d, "o.md")
    c = cells_ok()
    bad = dict(c)
    bad[(2024, "Business")] += 1
    code, text = run_main([], c, bad, out)
    assert code == 1 and "DIFFERENCES" in text and "cell 2024 Business: Spark" in text and "total:" in text
    assert not os.path.exists(out)
    shutil.rmtree(d)


def test_both_sides_agreeing_with_each_other_but_not_with_the_record_fail():
    d = tmp()
    out = os.path.join(d, "o.md")
    c = cells_ok()
    c[(2022, "Risk Factors")] += 1
    code, text = run_main([], c, c, out)
    assert code == 1 and "recorded" in text and not os.path.exists(out)
    shutil.rmtree(d)


def test_a_missing_cell_counts_as_zero_and_an_extra_cell_is_reported():
    c = cells_ok()
    short = {k: v for k, v in c.items() if k != (2022, "MD&A")}
    assert A.compare(short, c) == []          # that cell is 0 in both
    extra = dict(c)
    extra[(2021, "Business")] = 5
    diffs = A.compare(extra, c)
    assert any("outside the 15" in x for x in diffs)


def test_connection_string_never_in_output_even_when_the_client_fails():
    d = tmp()
    lines = []

    def bad_client(e):
        class Boom(Exception):
            code = 13
        raise_in = Boom(f"auth failed for {FAKE_URI}")

        class C:
            def __getitem__(self, n):
                class Db:
                    def __getitem__(self, m):
                        class Co:
                            def aggregate(self, p):
                                raise raise_in
                        return Co()
                return Db()
        return C()
    code = A.main(["--mongo-only"], env={A.READ_ENV: FAKE_URI}, log=lines.append, out=os.path.join(d, "o.md"), client_fn=bad_client)
    text = "\n".join(lines)
    assert code == 1 and "Boom (server code 13)" in text and "Sup3rSecret" not in text and FAKE_URI not in text
    shutil.rmtree(d)


def test_env_variable_choice_and_missing_variable():
    try:
        A.make_client({"_writer": ""})
    except A.StopRun as e:
        assert A.READ_ENV in str(e) and A.WRITE_ENV not in str(e)
    else:
        raise AssertionError("must stop")
    try:
        A.make_client({"_writer": "1", A.READ_ENV: FAKE_URI})
    except A.StopRun as e:
        assert A.WRITE_ENV in str(e) and FAKE_URI not in str(e)
    else:
        raise AssertionError("must stop")


def test_single_side_modes_print_and_write_nothing():
    d = tmp()
    out = os.path.join(d, "o.md")
    c = cells_ok()
    code, text = run_main(["--spark-only"], c, c, out)
    assert code == 0 and "Spark SQL: total 145414" in text and "MongoDB" not in text and not os.path.exists(out)
    code, text = run_main(["--mongo-only"], c, c, out)
    assert code == 0 and "MongoDB: total 145414" in text and "Spark SQL" not in text and not os.path.exists(out)
    # a single-side mode does not compare, so even a wrong count is only printed
    bad = dict(c)
    bad[(2022, "Business")] += 7
    code, text = run_main(["--mongo-only"], c, bad, out)
    assert code == 0 and not os.path.exists(out)
    shutil.rmtree(d)


def test_mongo_side_uses_one_group_on_year_and_section():
    c = cells_ok()
    client = FakeClient(c)
    got, info = A.mongo_side(client)
    assert got == c and client.coll.pipeline == A.PIPELINE and "$group" in client.coll.pipeline[0] and info["elapsed_s"] >= 0


def make_parse_root(root, years=A.YEARS, with_section=True, folder_names=None):
    for i, y in enumerate(years):
        name = folder_names[i] if folder_names else str(y)
        os.makedirs(os.path.join(root, name))
        df = pd.DataFrame({"accession": [f"a{y}{k}" for k in range(5)], "sentence": ["text"] * 5})
        if with_section:
            df["section"] = ["Business", "Business", "MD&A", "Risk Factors", "Risk Factors"]
        df.to_parquet(os.path.join(root, name, "sentences.parquet"))


def test_no_section_column_stops_and_prints_the_columns():
    d = tmp()
    make_parse_root(d, with_section=False)
    try:
        A.spark_side(d)
    except A.StopRun as e:
        assert "no section column" in str(e) and "accession" in str(e)
    else:
        raise AssertionError("must stop")
    shutil.rmtree(d)


def test_year_must_come_from_the_folder_name():
    assert A.year_of("data/parse10k/2024/sentences.parquet") == 2024
    try:
        A.year_of("data/parse10k/latest/sentences.parquet")
    except A.StopRun as e:
        assert "cannot take a year" in str(e)
    else:
        raise AssertionError("must stop")
    d = tmp()
    try:
        A.parse_files(d)          # folders missing
    except A.StopRun as e:
        assert "missing" in str(e)
    else:
        raise AssertionError("must stop")
    shutil.rmtree(d)


def spark_available():
    try:
        import pyspark  # noqa: F401
    except ImportError:
        return False, "pyspark is not installed"
    if A.java_version() is None:
        return False, "Java is missing"
    return True, ""


def test_spark_side_on_a_small_parquet_folder():
    ok, why = spark_available()
    if not ok:
        print(f"SKIP test_spark_side_on_a_small_parquet_folder: {why}")
        return
    d = tmp()
    make_parse_root(d)
    cells, info = A.spark_side(d)
    assert cells == {(y, s): n for y in A.YEARS for s, n in (("Business", 2), ("MD&A", 1), ("Risk Factors", 2))}
    assert info["elapsed_s"] >= 0 and info["pyspark"] and info["java"]
    shutil.rmtree(d)


def test_spark_side_without_java_stops_with_a_clear_message():
    d = tmp()
    make_parse_root(d)
    saved = A.java_version
    A.java_version = lambda: None
    try:
        A.spark_side(d)
    except A.StopRun as e:
        assert "Java was not found" in str(e) and "nothing was installed" in str(e)
    else:
        raise AssertionError("must stop")
    finally:
        A.java_version = saved
    shutil.rmtree(d)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
