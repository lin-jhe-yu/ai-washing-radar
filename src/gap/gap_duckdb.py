"""The claim-gap score and the main-test counts re-implemented in DuckDB SQL and checked against the registered outputs (docs/decisions.md
"Pre-registration: claim-gap score and validation", "Company-year table and claim-gap score built", "Main test: counts before the single run").
Read only for the existing files: the script writes only docs/results/duckdb_check.md (refused if it exists; there is no --force) and never writes
data/gap/company_year.parquet. Nothing estimates the main model; no network; no sentence text.
Run from the repository root:
  python src/gap/gap_duckdb.py
Inputs: data/student/sentence_labels_routed.parquet (columns accession, section, final_label), data/bulk/filings.parquet, data/bulk/entities.parquet and
data/gap/company_year.parquet (rd, revenue, log_revenue as inputs, and the reference for the comparison).
Steps (all in SQL): (1) c and n per operating-company 10-K (cik = the smallest cik of the accession, SIC 6189 excluded; Business and MD&A sentences, final_label);
(2) p0 per filing year, specificity = (c + 2 * p0) / (n + 2), main-population flag (AI group, n >= 1, R&D present, revenue present and positive, R&D not negative);
(3) percentile ranks within the filing year with the AVERAGE rank for ties, (rank - 1) / (N - 1), built explicitly from window functions (rank() gives the lowest rank of
a tie, so the mean rank is rank + (ties - 1) / 2); (4) gap = rank_specificity - rank_rd_over_revenue; (5) the 12-month Item 4.02 indicator with the rules of
src/analysis/event_counts.py (events strictly after the filing date, window end inclusive, a 10-K counts only if its window ended on or before the latest filing date,
every (cik, accession) row of an 8-K counts, so co-registrants are found), read from filings.parquet, and the counts of the test population by filing year.
Checks: row-by-row comparison with company_year.parquet (c, n, rd_over_revenue, specificity, both ranks, gap) and the registered counts. If a registered count differs or a row
differs by more than 1e-9, the script prints the difference and stops without writing the file. Stops if duckdb is not installed (nothing is installed).
"""
import os
import sys
import time

TABLE = "data/gap/company_year.parquet"
ROUTED = "data/student/sentence_labels_routed.parquet"
FILINGS = "data/bulk/filings.parquet"
ENTITIES = "data/bulk/entities.parquet"
OUT_MD = "docs/results/duckdb_check.md"
TOL = 1e-9
YEARS = (2022, 2023, 2024, 2025, 2026)
TEST_YEARS = (2022, 2023, 2024, 2025)
REGISTERED = {"10-Ks": 2700, "events": 61, "companies with an event": 54, "companies": 1055,
              "by_year": {2022: (590, 14), 2023: (647, 18), 2024: (713, 17), 2025: (750, 12)}}  # docs/decisions.md "Main test result"
COMPARED = ("c", "n", "rd_over_revenue", "specificity", "rank_specificity", "rank_rd_over_revenue", "gap")


class StopRun(Exception):
    pass


def connect():
    try:
        import duckdb
    except ImportError:
        raise StopRun("duckdb is not installed; nothing was installed") from None
    return duckdb.connect()


def rank_pct_sql(source, value, partition="filing_year", key="accession"):
    """SQL of the percentile rank of `value` within `partition` over the rows of `source`: (average rank - 1) / (N - 1). The average rank of a tie is
    rank() + (number of tied rows - 1) / 2, because rank() gives the lowest rank of the tie. Returns a query with the columns `key` and rank_<value>."""
    return (f"SELECT {key}, ((rank() OVER (PARTITION BY {partition} ORDER BY {value}) "
            f"+ (count(*) OVER (PARTITION BY {partition}, {value}) - 1) / 2.0) - 1) "
            f"/ (count(*) OVER (PARTITION BY {partition}) - 1) AS rank_{value} FROM {source}")


def build_scores(con, routed=ROUTED, filings=FILINGS, entities=ENTITIES, table=TABLE):
    """Steps 1 to 4. Creates the table `scored` (one row per operating-company 10-K) and returns the number of rows."""
    con.execute(f"""
      CREATE OR REPLACE TABLE tenk AS
      SELECT f.accession, min(f.cik) AS cik, min(f.filing_date) AS filing_date, CAST(substr(min(f.filing_date), 1, 4) AS INTEGER) AS filing_year
      FROM read_parquet('{filings}') f
      WHERE f.form = '10-K'
      GROUP BY f.accession""")
    con.execute(f"""
      CREATE OR REPLACE TABLE tenk_op AS
      SELECT t.* FROM tenk t
      LEFT JOIN (SELECT cik, any_value(sic) AS sic FROM read_parquet('{entities}') GROUP BY cik) e ON e.cik = t.cik
      WHERE t.filing_year BETWEEN {YEARS[0]} AND {YEARS[-1]} AND (e.sic IS NULL OR trim(e.sic) <> '6189')""")
    con.execute(f"""
      CREATE OR REPLACE TABLE cn AS
      SELECT accession,
             count(*) FILTER (WHERE final_label IN ('concrete', 'vague')) AS n,
             count(*) FILTER (WHERE final_label = 'concrete') AS c
      FROM read_parquet('{routed}')
      WHERE section IN ('Business', 'MD&A')
      GROUP BY accession""")
    con.execute(f"CREATE OR REPLACE TABLE ai AS SELECT DISTINCT accession FROM read_parquet('{routed}')")
    con.execute(f"""
      CREATE OR REPLACE TABLE base AS
      SELECT t.accession, t.cik, t.filing_date, t.filing_year,
             (a.accession IS NOT NULL) AS has_ai,
             coalesce(cn.c, 0) AS c, coalesce(cn.n, 0) AS n, r.rd, r.revenue, r.log_revenue,
             CASE WHEN r.rd IS NOT NULL AND r.revenue > 0 AND r.rd >= 0 THEN r.rd / r.revenue END AS rd_over_revenue,
             ((a.accession IS NOT NULL) AND coalesce(cn.n, 0) >= 1 AND r.rd IS NOT NULL AND r.revenue IS NOT NULL
              AND r.revenue > 0 AND r.rd >= 0) AS main_population
      FROM tenk_op t
      LEFT JOIN cn ON cn.accession = t.accession
      LEFT JOIN ai a ON a.accession = t.accession
      LEFT JOIN (SELECT accession, rd, revenue, log_revenue FROM read_parquet('{table}')) r ON r.accession = t.accession""")
    con.execute("""
      CREATE OR REPLACE TABLE p0 AS
      SELECT filing_year, CAST(sum(c) AS DOUBLE) / CAST(sum(n) AS DOUBLE) AS p0
      FROM base WHERE main_population GROUP BY filing_year""")
    con.execute("""
      CREATE OR REPLACE TABLE main_scored AS
      SELECT b.accession, b.filing_year, b.rd_over_revenue, (b.c + 2 * p0.p0) / (b.n + 2) AS specificity
      FROM base b JOIN p0 USING (filing_year) WHERE b.main_population""")
    con.execute(f"""
      CREATE OR REPLACE TABLE rk AS
      SELECT s.accession, rs.rank_specificity, rr.rank_rd_over_revenue
      FROM main_scored s
      JOIN ({rank_pct_sql('main_scored', 'specificity')}) rs USING (accession)
      JOIN ({rank_pct_sql('main_scored', 'rd_over_revenue')}) rr USING (accession)""")
    con.execute("""
      CREATE OR REPLACE TABLE scored AS
      SELECT b.*, s.specificity, k.rank_specificity, k.rank_rd_over_revenue, k.rank_specificity - k.rank_rd_over_revenue AS gap
      FROM base b
      LEFT JOIN main_scored s ON s.accession = b.accession
      LEFT JOIN rk k ON k.accession = b.accession""")
    return con.execute("SELECT count(*) FROM scored").fetchone()[0]


def build_events(con, filings=FILINGS, test_years=TEST_YEARS, months=12):
    """Step 5: the Item 4.02 indicator of the test population (main population, the test filing years, a complete window); creates the table `test_pop`."""
    con.execute(f"""
      CREATE OR REPLACE TABLE latest AS SELECT max(CAST(filing_date AS DATE)) AS d FROM read_parquet('{filings}')""")
    con.execute(f"""
      CREATE OR REPLACE TABLE ev AS
      SELECT cik, CAST(filing_date AS DATE) AS edate
      FROM read_parquet('{filings}')
      WHERE form = '8-K' AND list_contains(list_transform(string_split(items, ','), lambda x: trim(x)), '4.02')""")
    ys = ", ".join(str(y) for y in test_years)
    con.execute(f"""
      CREATE OR REPLACE TABLE test_pop AS
      SELECT s.accession, s.cik, s.filing_year,
             EXISTS (SELECT 1 FROM ev WHERE ev.cik = s.cik AND ev.edate > CAST(s.filing_date AS DATE)
                     AND ev.edate <= CAST(s.filing_date AS DATE) + INTERVAL {months} MONTH) AS event
      FROM scored s, latest
      WHERE s.main_population AND s.filing_year IN ({ys})
        AND CAST(s.filing_date AS DATE) + INTERVAL {months} MONTH <= latest.d""")
    return con.execute("SELECT count(*) FROM test_pop").fetchone()[0]


def event_counts(con):
    """Counts of the test population: totals and by filing year."""
    tot = con.execute("""SELECT count(*), count(*) FILTER (WHERE event), count(DISTINCT cik) FILTER (WHERE event), count(DISTINCT cik) FROM test_pop""").fetchone()
    by = {int(y): (int(n), int(e)) for y, n, e in con.execute(
        "SELECT filing_year, count(*), count(*) FILTER (WHERE event) FROM test_pop GROUP BY filing_year ORDER BY filing_year").fetchall()}
    return {"10-Ks": int(tot[0]), "events": int(tot[1]), "companies with an event": int(tot[2]), "companies": int(tot[3]), "by_year": by}


def compare(con, table=TABLE):
    """Row-by-row comparison of `scored` with the reference table: rows compared, maximum absolute difference and rows differing by more than the tolerance for
    each compared column (a value missing on one side only counts as a difference); also the accessions found on one side only."""
    con.execute(f"CREATE OR REPLACE TABLE ref AS SELECT * FROM read_parquet('{table}')")
    one_sided = con.execute("""SELECT (SELECT count(*) FROM scored s WHERE NOT EXISTS (SELECT 1 FROM ref r WHERE r.accession = s.accession)),
                                      (SELECT count(*) FROM ref r WHERE NOT EXISTS (SELECT 1 FROM scored s WHERE s.accession = r.accession))""").fetchone()
    rows = con.execute("SELECT count(*) FROM scored s JOIN ref r USING (accession)").fetchone()[0]
    out = {}
    for col in COMPARED:
        q = f"""SELECT count(*) FILTER (WHERE s.{col} IS NOT NULL OR r.{col} IS NOT NULL),
                       coalesce(max(abs(CAST(s.{col} AS DOUBLE) - CAST(r.{col} AS DOUBLE))), 0.0),
                       count(*) FILTER (WHERE (s.{col} IS NULL) <> (r.{col} IS NULL)
                                          OR abs(CAST(s.{col} AS DOUBLE) - CAST(r.{col} AS DOUBLE)) > {TOL})
                FROM scored s JOIN ref r USING (accession)"""
        n, mx, bad = con.execute(q).fetchone()
        out[col] = {"values compared": int(n), "max abs difference": float(mx), "rows differing": int(bad)}
    return {"rows": int(rows), "only in DuckDB": int(one_sided[0]), "only in the reference": int(one_sided[1]), "columns": out}


def differences(cmp_, counts, expected):
    """Lines describing every difference from zero or from the registered counts (empty if none)."""
    d = []
    if cmp_["only in DuckDB"] or cmp_["only in the reference"]:
        d.append(f"accessions on one side only: {cmp_['only in DuckDB']} in DuckDB, {cmp_['only in the reference']} in the reference")
    for col, r in cmp_["columns"].items():
        if r["rows differing"]:
            d.append(f"{col}: {r['rows differing']} rows differ by more than {TOL}; maximum absolute difference {r['max abs difference']:.3g}")
    if expected is not None:
        for k in ("10-Ks", "events", "companies with an event", "companies"):
            if counts[k] != expected[k]:
                d.append(f"{k}: DuckDB {counts[k]}, registered {expected[k]}")
        if counts["by_year"] != {y: tuple(v) for y, v in expected["by_year"].items()}:
            d.append(f"by filing year (10-Ks, events): DuckDB {counts['by_year']}, registered {expected['by_year']}")
    return d


def build_report(cmp_, counts, expected, timing):
    L = ["# DuckDB check of the claim-gap score and the main-test counts", "",
         "Counts and comparison only; no sentence text; the main model was not estimated. The score steps and the 12-month Item 4.02 indicator were re-implemented in "
         "DuckDB SQL (src/gap/gap_duckdb.py) and compared with the registered outputs: data/gap/company_year.parquet (script src/gap/build_company_year.py, commit aa35e9f) "
         "and the counts of docs/decisions.md \"Main test result\". M = measured. The average rank of a tie is built explicitly (rank() + (ties - 1) / 2), because rank() "
         "alone gives the lowest rank of a tie.", "",
         "## Row-by-row comparison with data/gap/company_year.parquet", "",
         f"Rows compared: {cmp_['rows']}; accessions only in DuckDB: {cmp_['only in DuckDB']}; only in the reference: {cmp_['only in the reference']}. "
         f"Tolerance {TOL}. A value present on one side only counts as a difference.", "",
         "| column | values compared | maximum absolute difference | rows differing by more than 1e-9 |", "|---|---|---|---|"]
    L += [f"| {c} | {r['values compared']} | {r['max abs difference']:.3g} | {r['rows differing']} |" for c, r in cmp_["columns"].items()]
    if expected is None:
        L += ["", "## Main-test counts", "", f"No registered counts were supplied. DuckDB: {counts['10-Ks']} 10-Ks, {counts['events']} events, "
              f"{counts['companies with an event']} companies with an event, {counts['companies']} companies."]
    else:
        L += ["", "## Main-test counts (12-month Item 4.02 window, test population) against the registered counts", "",
              "| quantity | DuckDB | registered |", "|---|---|---|"]
        for k in ("10-Ks", "events", "companies with an event", "companies"):
            L.append(f"| {k} | {counts[k]} | {expected[k]} |")
        L += ["", "| filing year | DuckDB 10-Ks | DuckDB events | registered 10-Ks | registered events |", "|---|---|---|---|---|"]
        for y in sorted(counts["by_year"]):
            L.append(f"| {y} | {counts['by_year'][y][0]} | {counts['by_year'][y][1]} | {expected['by_year'][y][0]} | {expected['by_year'][y][1]} |")
    L += ["", "All compared columns agree" + (" and all registered counts agree." if expected is not None else ".") if not differences(cmp_, counts, expected) else "DIFFERENCES FOUND.", "",
          "## Timing (one run each, n = 1)", "",
          f"- DuckDB, steps 1 to 4 (counts, p0, specificity, ranks, gap): {timing['steps 1 to 4']:.2f} s",
          f"- DuckDB, step 5 (the 12-month Item 4.02 indicator and the counts): {timing['step 5']:.2f} s",
          "- The pandas build for comparison: not measured (its run log, which also includes the time to read the XBRL members, is not in the repository)."]
    return "\n".join(L) + "\n"


def run(routed=ROUTED, filings=FILINGS, entities=ENTITIES, table=TABLE, out_md=OUT_MD, expected=REGISTERED, log=print, con=None):
    if os.path.exists(out_md):
        raise StopRun(f"{out_md} exists; it is not overwritten and this script has no option to force it")
    con = con or connect()
    t0 = time.perf_counter()
    nrows = build_scores(con, routed, filings, entities, table)
    t1 = time.perf_counter()
    build_events(con, filings)
    counts = event_counts(con)
    t2 = time.perf_counter()
    cmp_ = compare(con, table)
    timing = {"steps 1 to 4": t1 - t0, "step 5": t2 - t1}
    log(f"scored 10-Ks: {nrows}; rows compared with the reference: {cmp_['rows']}")
    for c, r in cmp_["columns"].items():
        log(f"  {c}: values compared {r['values compared']}, max abs difference {r['max abs difference']:.3g}, rows differing {r['rows differing']}")
    log(f"test population (DuckDB): {counts['10-Ks']} 10-Ks, {counts['events']} events, {counts['companies with an event']} companies with an event, "
        f"{counts['companies']} companies; by year {counts['by_year']}")
    diff = differences(cmp_, counts, expected)
    if diff:
        raise StopRun("difference from the registered outputs (nothing was written):\n  " + "\n  ".join(diff))
    report = build_report(cmp_, counts, expected, timing)
    os.makedirs(os.path.dirname(out_md) or ".", exist_ok=True)
    with open(out_md, "x", encoding="utf-8") as f:
        f.write(report)
    log(f"timing: steps 1 to 4 {timing['steps 1 to 4']:.2f} s, step 5 {timing['step 5']:.2f} s")
    log(f"written: {out_md}")
    return cmp_, counts, timing


def main(argv=None):
    if argv:
        print("STOP: this script takes no options (there is no --force)")
        return 1
    try:
        run()
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
