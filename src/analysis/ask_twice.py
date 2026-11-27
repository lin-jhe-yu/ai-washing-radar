"""Ask it twice: the same number computed by two class tools and compared.

The number is the count of AI sentences by filing year and section (15 cells and the total).
  Spark SQL side:  a local-mode SparkSession (master local[2], UI off) reads data/parse10k/<year>/sentences.parquet for 2022 to 2026 (the year comes
                   from the folder name), registers a temp view and runs one SQL statement that groups by year and section.
  MongoDB side:    one $group stage on year and section over aiwr.sentences. The connection string is read only from the environment variable
                   MDB_MCP_CONNECTION_STRING (the read-only user) or, with --writer, from MONGODB_URI. It is never printed and never written to a file;
                   an error is reduced to the exception class and the server error code.
Run from the repository root (not run yet on the real data; no network in the tests):
  python src/analysis/ask_twice.py                 # both sides, cell by cell comparison, writes docs/results/ask_it_twice.md (refuses to overwrite)
  python src/analysis/ask_twice.py --spark-only    # prints the Spark side, compares nothing, writes nothing
  python src/analysis/ask_twice.py --mongo-only    # prints the MongoDB side, compares nothing, writes nothing
  python src/analysis/ask_twice.py --writer        # use MONGODB_URI instead of MDB_MCP_CONNECTION_STRING
Output is counts, timings and versions only: no sentence text and no connection string. On any difference between the two sides, or between a side and
the recorded totals, the differing cells are printed, nothing is written and the exit code is 1; no number is edited to make them agree.
Stops: a parse folder has no section column, or a year cannot be taken from its path (Spark side), or a variable is missing, or a side fails.
Limits (also written in the result file): Spark ran in local mode on one machine against about 16 MB of Parquet, MongoDB ran on the Atlas free tier,
one run each (n = 1); the elapsed times are not a speed comparison of the two systems.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

PARSE_ROOT = "data/parse10k"
OUT = "docs/results/ask_it_twice.md"
YEARS = (2022, 2023, 2024, 2025, 2026)
SECTIONS = ("Business", "MD&A", "Risk Factors")
DB_NAME, COLL = "aiwr", "sentences"
READ_ENV, WRITE_ENV = "MDB_MCP_CONNECTION_STRING", "MONGODB_URI"
# Recorded counts (docs/results; read there, not computed here).
EXPECTED_TOTAL = 145414
EXPECTED_SECTION = {"Business": 52213, "MD&A": 12238, "Risk Factors": 80963}
EXPECTED_YEAR = {2022: 8120, 2023: 9945, 2024: 23413, 2025: 39818, 2026: 64118}
SQL = "SELECT year, section, COUNT(*) AS n FROM sentences_pq GROUP BY year, section ORDER BY year, section"
PIPELINE = [{"$group": {"_id": {"year": "$year", "section": "$section"}, "n": {"$sum": 1}}}]


class StopRun(Exception):
    pass


# ------------------------------------------------------------------------------------------------------------------------ Spark side

def year_of(path):
    """The filing year from the folder name of a parse file (data/parse10k/<year>/sentences.parquet); stops if it is not four digits."""
    name = os.path.basename(os.path.dirname(path))
    if not re.fullmatch(r"\d{4}", name):
        raise StopRun(f"cannot take a year from the folder name of {path}")
    return int(name)


def parse_files(root=PARSE_ROOT, years=YEARS):
    files = []
    for y in years:
        p = os.path.join(root, str(y), "sentences.parquet")
        if not os.path.exists(p):
            raise StopRun(f"missing {p}")
        if year_of(p) != y:
            raise StopRun(f"year of {p} is not {y}")
        files.append((y, p))
    return files


def check_columns(files):
    """Stops, printing the column names, if a file has no section column."""
    import pyarrow.parquet as pq
    for _, p in files:
        names = pq.read_schema(p).names
        if "section" not in names:
            raise StopRun(f"{p} has no section column; columns: {names}")


def java_version():
    try:
        r = subprocess.run(["java", "-version"], capture_output=True, text=True, timeout=30)
        first = (r.stderr or r.stdout).strip().splitlines()
        return first[0] if first and r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def spark_side(root=PARSE_ROOT, years=YEARS):
    """({(year, section): n}, info). The elapsed time covers the Parquet read, the temp view and the SQL statement (n = 1)."""
    files = parse_files(root, years)
    check_columns(files)
    jv = java_version()
    if jv is None:
        raise StopRun("Java was not found; the Spark side needs a Java runtime (nothing was installed)")
    try:
        import pyspark
        from pyspark.sql import SparkSession, functions as F
    except ImportError:
        raise StopRun("pyspark is not installed (nothing was installed)")
    spark = (SparkSession.builder.master("local[2]").appName("ask-it-twice").config("spark.ui.enabled", "false")
             .config("spark.sql.shuffle.partitions", "2").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        t0 = time.time()
        df = None
        for y, p in files:
            part = spark.read.parquet(p).select("section").withColumn("year", F.lit(y))
            df = part if df is None else df.unionByName(part)
        df.createOrReplaceTempView("sentences_pq")
        rows = spark.sql(SQL).collect()
        elapsed = time.time() - t0
        cells = {(int(r["year"]), r["section"]): int(r["n"]) for r in rows}
        return cells, {"elapsed_s": elapsed, "pyspark": pyspark.__version__, "java": jv}
    finally:
        spark.stop()


# --------------------------------------------------------------------------------------------------------------------- MongoDB side

def describe_error(e):
    """The exception class and the server error code only (the message can hold the host name or the connection string)."""
    code = getattr(e, "code", None)
    return type(e).__name__ + (f" (server code {code})" if code is not None else "")


def make_client(env):
    """(client, which variable) from the environment; the string is never returned in a message."""
    name = WRITE_ENV if env.get("_writer") else READ_ENV
    uri = env.get(name)
    if not uri:
        raise StopRun(f"environment variable {name} is not set")
    try:
        import pymongo
        return pymongo.MongoClient(uri, serverSelectionTimeoutMS=20000), name
    except ImportError:
        raise StopRun("pymongo is not installed (nothing was installed)")
    except Exception as e:
        raise StopRun(f"cannot create the MongoDB client: {describe_error(e)}")


def mongo_side(client):
    """({(year, section): n}, info). Elapsed covers the aggregation (n = 1)."""
    try:
        t0 = time.time()
        docs = list(client[DB_NAME][COLL].aggregate(PIPELINE))
        elapsed = time.time() - t0
    except Exception as e:
        raise StopRun(f"the MongoDB aggregation failed: {describe_error(e)}")
    cells = {(int(d["_id"]["year"]), d["_id"]["section"]): int(d["n"]) for d in docs}
    return cells, {"elapsed_s": elapsed}


# ---------------------------------------------------------------------------------------------------------------------- comparison

def grid(cells, years=YEARS, sections=SECTIONS):
    """All 15 cells (a missing cell is 0), and the total."""
    g = {(y, s): cells.get((y, s), 0) for y in years for s in sections}
    extra = {k: v for k, v in cells.items() if k not in g}
    return g, sum(g.values()), extra


def compare(spark_cells, mongo_cells):
    """List of differences (text lines): cell by cell between the sides, the total, and each side against the recorded totals. Empty list = all equal."""
    diffs = []
    gs, ts, xs = grid(spark_cells)
    gm, tm, xm = grid(mongo_cells)
    for k in sorted(gs):
        if gs[k] != gm[k]:
            diffs.append(f"cell {k[0]} {k[1]}: Spark {gs[k]}, MongoDB {gm[k]}")
    if ts != tm:
        diffs.append(f"total: Spark {ts}, MongoDB {tm}")
    for name, extra in (("Spark", xs), ("MongoDB", xm)):
        for k, v in sorted(extra.items(), key=str):
            diffs.append(f"{name} has a cell outside the 15 expected: {k} = {v}")
    for name, g, t in (("Spark", gs, ts), ("MongoDB", gm, tm)):
        if t != EXPECTED_TOTAL:
            diffs.append(f"{name} total {t}, recorded {EXPECTED_TOTAL}")
        for s, want in EXPECTED_SECTION.items():
            got = sum(g[(y, s)] for y in YEARS)
            if got != want:
                diffs.append(f"{name} section {s} {got}, recorded {want}")
        for y, want in EXPECTED_YEAR.items():
            got = sum(g[(y, s)] for s in SECTIONS)
            if got != want:
                diffs.append(f"{name} year {y} {got}, recorded {want}")
    return diffs


def print_side(name, cells, info, log):
    g, total, _ = grid(cells)
    log(f"{name}: total {total}, elapsed {info['elapsed_s']:.2f} s (n = 1)")
    for k in sorted(g):
        log(f"  {k[0]} {k[1]}: {g[k]}")


def result_md(spark_cells, spark_info, mongo_cells, mongo_info):
    gs, ts, _ = grid(spark_cells)
    gm, tm, _ = grid(mongo_cells)
    ln = ["# Ask it twice: AI sentences by filing year and section, Spark SQL and MongoDB", "",
          "Counts, timings and versions only (M = measured). The same number was computed by two tools and compared cell by cell: "
          f"{len(gs)} cells and the total, all equal; each side also equals the recorded totals (total {EXPECTED_TOTAL:,}; by section and by year as in docs/results). "
          "Generated by src/analysis/ask_twice.py.", "",
          "| filing year | section | Spark SQL | MongoDB |", "|---|---|---|---|"]
    for k in sorted(gs):
        ln.append(f"| {k[0]} | {k[1]} | {gs[k]:,} | {gm[k]:,} |")
    ln += [f"| total | all | {ts:,} | {tm:,} |", "",
           "## Timings and versions (M, one run each)", "",
           f"- Spark SQL (read of five Parquet files, temp view, query): {spark_info['elapsed_s']:.2f} s; pyspark {spark_info['pyspark']}; {spark_info['java']}; master local[2], UI off.",
           f"- MongoDB aggregation on aiwr.sentences: {mongo_info['elapsed_s']:.2f} s.", "",
           "## The two queries", "", "Spark SQL (temp view sentences_pq with a year column taken from the folder name and the section column of the file):", "",
           "```sql", SQL, "```", "", "MongoDB aggregation on aiwr.sentences:", "", "```json", json.dumps(PIPELINE), "```", "",
           "## Limits", "",
           "- Spark ran in local mode on one machine against about 16 MB of Parquet; this is a correctness check of one number, not a scale test.",
           "- MongoDB ran on the Atlas free tier, over the sentences collection loaded from the routed file (docs/decisions.md, Atlas load).",
           "- One run each (n = 1): the elapsed times include start-up and network effects and are not a speed comparison of the two systems.",
           "- The check shows that the two tools agree on counts; it does not show that the sentences are AI claims of any kind, and it says nothing about any company.", ""]
    return "\n".join(ln)


# --------------------------------------------------------------------------------------------------------------------------- driver

def main(argv=None, env=None, log=print, out=OUT, root=PARSE_ROOT, spark_fn=None, client_fn=None):
    """Returns the exit code. spark_fn() and client_fn(env) can be replaced in tests (no Spark, no network)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--spark-only", action="store_true")
    mode.add_argument("--mongo-only", action="store_true")
    ap.add_argument("--writer", action="store_true", help=f"use {WRITE_ENV} instead of {READ_ENV}")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    env = dict(os.environ if env is None else env)
    env["_writer"] = "1" if a.writer else ""
    spark_fn = spark_fn or (lambda: spark_side(root))
    client_fn = client_fn or (lambda e: make_client(e)[0])
    both = not (a.spark_only or a.mongo_only)
    try:
        if both and os.path.exists(out):
            raise StopRun(f"{out} already exists; it is never overwritten (no --force)")
        sc = si = mc = mi = None
        if not a.mongo_only:
            sc, si = spark_fn()
            if a.spark_only:
                print_side("Spark SQL", sc, si, log)
                log(f"pyspark {si['pyspark']}; {si['java']}")
        if not a.spark_only:
            mc, mi = mongo_side(client_fn(env))
            if a.mongo_only:
                print_side("MongoDB", mc, mi, log)
        if not both:
            return 0
        print_side("Spark SQL", sc, si, log)
        print_side("MongoDB", mc, mi, log)
        diffs = compare(sc, mc)
        if diffs:
            log("DIFFERENCES (nothing written, no number edited):")
            for d in diffs:
                log("  " + d)
            return 1
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "x") as f:
            f.write(result_md(sc, si, mc, mi))
        log(f"ASK IT TWICE PASS: 15 cells and the total are equal; wrote {out}")
        return 0
    except StopRun as e:
        log(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
