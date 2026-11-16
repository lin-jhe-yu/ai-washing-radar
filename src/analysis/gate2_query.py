"""Gate 2 check: query stats.parquet and sentences.parquet with DuckDB and compare with reference values.

Usage: python src/analysis/gate2_query.py [directory]   (default: data/gate2_check)
Reference values: measured 2026-11-10, fixed parser, --prefix 2025/.
"""
import os
import sys

import duckdb

EXPECTED = {
    "files": 57,
    "sentences": 391,
    "Business": 109,
    "MD&A": 18,
    "Risk Factors": 264,
    "total_chars": 21386857,
}


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else "data/gate2_check"
    stats = os.path.join(d, "stats.parquet")
    sents = os.path.join(d, "sentences.parquet")
    con = duckdb.connect()
    files = int(con.execute("SELECT COUNT(DISTINCT accession) FROM read_parquet(?)", [stats]).fetchone()[0])
    total_chars = int(con.execute("SELECT SUM(total_chars) FROM read_parquet(?)", [stats]).fetchone()[0])
    n_sent = int(con.execute("SELECT COUNT(*) FROM read_parquet(?)", [sents]).fetchone()[0])
    by_section = {
        str(sec): int(n)
        for sec, n in con.execute(
            "SELECT section, COUNT(*) FROM read_parquet(?) GROUP BY section ORDER BY section", [sents]
        ).fetchall()
    }

    print(f"files={files}")
    print(f"sentences={n_sent}")
    print(f"by_section={by_section}")
    print(f"total_chars={total_chars}")

    computed = {
        "files": files,
        "sentences": n_sent,
        "Business": by_section.get("Business"),
        "MD&A": by_section.get("MD&A"),
        "Risk Factors": by_section.get("Risk Factors"),
        "total_chars": total_chars,
    }
    mismatches = [f"{k}: computed {computed[k]} expected {v}" for k, v in EXPECTED.items() if computed[k] != v]
    assert not mismatches, "GATE2 QUERY FAIL: " + "; ".join(mismatches)
    print("GATE2 QUERY PASS")


if __name__ == "__main__":
    main()
