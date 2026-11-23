"""Tests for src/analysis/panel_check.py with small synthetic tables only (never touches data/).
Run from the repo root: python tests/test_panel_check.py (or pytest)."""
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import numpy as np
import pandas as pd

import panel_check as P

A, B, C, D, E_ = 1, 2, 3, 4, 5  # E_ is an asset-backed issuer (SIC 6189)


def example():
    """(company, year, section, before, after) rows of the hand-made example."""
    rows = []
    add = lambda cik, y, sec, b, a: rows.append((cik, y, sec, b, a))
    for b, a in (("concrete", "concrete"), ("concrete", "concrete"), ("vague", "vague"), ("risk", "risk")):
        add(A, 2022, "Business", b, a)
    add(A, 2022, "Risk Factors", "concrete", "concrete")  # a section outside the population
    add(A, 2026, "Business", "concrete", "vague")
    add(A, 2026, "MD&A", "vague", "vague")
    add(B, 2022, "Business", "vague", "concrete")
    add(B, 2022, "MD&A", "vague", "vague")
    for b, a in (("concrete", "concrete"), ("concrete", "concrete"), ("vague", "vague")):
        add(B, 2026, "Business", b, a)
    for b, a in (("concrete", "concrete"),) * 3 + (("vague", "vague"),):
        add(C, 2022, "Business", b, a)
    for b, a in (("vague", "vague"), ("vague", "vague"), ("concrete", "concrete")):
        add(D, 2026, "MD&A", b, a)
    for y in (2022, 2026):
        for _ in range(5):
            add(E_, y, "Business", "concrete", "concrete")
    return rows


def files(rows=None, drop_accessions_share=0.0, sentence_col=True):
    d = tempfile.mkdtemp()
    rows = rows or example()
    df = pd.DataFrame([{"accession": f"{c:010d}-{y % 100}-{y}", "year": y, "section": s, "label": b, "final_label": a} for c, y, s, b, a in rows])
    if sentence_col:
        df["sentence"] = [f"secret sentence text {i}" for i in range(len(df))]
    df["sid"] = range(len(df))
    rp = os.path.join(d, "routed.parquet")
    df.to_parquet(rp, index=False)
    acc = df.drop_duplicates("accession")
    fil = pd.DataFrame({"accession": acc["accession"], "cik": [int(a[:10]) for a in acc["accession"]]})
    fil = pd.concat([fil, fil.head(0)])
    if drop_accessions_share:
        fil = fil.iloc[int(len(fil) * drop_accessions_share):]
    fp = os.path.join(d, "filings.parquet")
    fil.to_parquet(fp, index=False)
    ents = pd.DataFrame({"cik": [A, B, C, D, E_], "sic": ["2834", "7372", "3674", None, "6189"]})  # D has no SIC
    ep = os.path.join(d, "entities.parquet")
    ents.to_parquet(ep, index=False)
    return {"d": d, "routed": rp, "filings": fp, "entities": ep}


def test_population_excludes_sections_and_sic_6189_and_counts_the_join():
    f = files()
    df, info = P.load(f["routed"], f["filings"], f["entities"])
    assert set(df["section"]) == {"Business", "MD&A"} and E_ not in set(df["cik"])
    assert info["join_share"] == 1.0 and info["sic6189_companies"] == 1 and info["sic6189_sentences"] == 10
    assert len(df) == 10 + 8 and info["sentences_bm"] == 28  # the Risk Factors row is gone before the count of Business and MD&A
    assert D in set(df["cik"])  # a company without a SIC is kept
    assert info["no_entity_row_sentences"] == 0 and info["no_sic_sentences"] == 3  # D has an entity row without a SIC: not the same as no row


def test_panel_membership_and_the_hand_made_shares():
    f = files()
    df, info = P.load(f["routed"], f["filings"], f["entities"])
    assert P.fixed_panel(df) == [A, B]  # C only in 2022, D only in 2026, E_ excluded
    r = P.analyse(df, min_panel=2, n_boot=200)
    ya, yb = r["all"].set_index("year"), r["fixed"].set_index("year")
    assert (ya.loc[2022, "companies"], ya.loc[2022, "sentences"]) == (3, 10) and (ya.loc[2026, "companies"], ya.loc[2026, "sentences"]) == (3, 8)
    assert abs(ya.loc[2022, "before share"] - 100 * 5 / 9) < 1e-9 and abs(ya.loc[2022, "after share"] - 100 * 6 / 9) < 1e-9
    assert abs(ya.loc[2026, "before share"] - 50.0) < 1e-9 and abs(ya.loc[2026, "after share"] - 37.5) < 1e-9
    assert (yb.loc[2022, "companies"], yb.loc[2022, "sentences"]) == (2, 6) and (yb.loc[2026, "companies"], yb.loc[2026, "sentences"]) == (2, 5)
    assert abs(yb.loc[2022, "before share"] - 40.0) < 1e-9 and abs(yb.loc[2022, "after share"] - 60.0) < 1e-9
    assert abs(yb.loc[2026, "before share"] - 60.0) < 1e-9 and abs(yb.loc[2026, "after share"] - 40.0) < 1e-9
    assert ya.loc[2022, "median per company"] == 4.0 and yb.loc[2022, "median per company"] == 3.0 and ya.loc[2023, "companies"] == 0
    ch = r["change"]
    assert abs(ch["all"][0] - (50.0 - 100 * 5 / 9)) < 1e-9 and abs(ch["all"][1] - (37.5 - 100 * 6 / 9)) < 1e-9
    assert abs(ch["panel"][0] - 20.0) < 1e-9 and abs(ch["panel"][1] + 20.0) < 1e-9
    assert abs(r["boot"]["before"][0] - 20.0) < 1e-9 and abs(r["boot"]["after"][0] + 20.0) < 1e-9


def test_bootstrap_is_company_level_reproducible_and_matches_a_brute_force_loop():
    rng = np.random.default_rng(3)
    n = 40
    c4 = np.zeros((n, 5, 4))
    c4[:, 0, :] = rng.integers(1, 6, (n, 4))
    c4[:, 4, :] = rng.integers(1, 6, (n, 4))
    a = P.bootstrap_change(c4, n_boot=300, seed=0)
    b = P.bootstrap_change(c4, n_boot=300, seed=0)
    assert a == b and a["before"][1] < a["before"][0] < a["before"][2] or a["before"][1] <= a["before"][0] <= a["before"][2]
    r = np.random.default_rng(0)
    w = r.multinomial(n, np.full(n, 1.0 / n), size=300)
    d = []
    for row in w:
        s = np.repeat(np.arange(n), row)  # whole companies, drawn with replacement
        t = c4[s].sum(axis=0)
        d.append(100 * t[4, 0] / (t[4, 0] + t[4, 1]) - 100 * t[0, 0] / (t[0, 0] + t[0, 1]))
    assert abs(a["before"][1] - np.percentile(d, 2.5)) < 1e-9 and abs(a["before"][2] - np.percentile(d, 97.5)) < 1e-9
    same = np.tile(c4[:1], (30, 1, 1))  # identical companies: every resample equals the sample, the interval collapses
    z = P.bootstrap_change(same, n_boot=100)
    assert abs(z["before"][1] - z["before"][0]) < 1e-9 and abs(z["before"][2] - z["before"][0]) < 1e-9


def test_stops_when_the_join_is_thin_or_the_panel_is_small():
    f = files(drop_accessions_share=0.5)
    try:
        P.load(f["routed"], f["filings"], f["entities"])
    except P.StopRun as e:
        assert "% of the accessions" in str(e) and "under 95%" in str(e)
    else:
        raise AssertionError("must stop")
    f = files()
    df, _ = P.load(f["routed"], f["filings"], f["entities"])
    try:
        P.analyse(df)  # the default minimum is 100 companies; the example has 2
    except P.StopRun as e:
        assert "2 companies, under 100" in str(e)
    else:
        raise AssertionError("must stop")
    buf = io.StringIO()
    md = os.path.join(f["d"], "r.md")
    try:
        P.run(f["routed"], f["filings"], f["entities"], md, log=lambda m: print(m, file=buf))
    except P.StopRun:
        pass
    assert not os.path.exists(md)  # nothing is written when the run stops


def test_section_is_appended_once_and_the_rest_of_the_file_is_unchanged():
    f = files()
    md = os.path.join(f["d"], "r.md")
    above = "# Student routing\n\ntext\n\n## Post-routing summary\n\ntable rows\n"
    open(md, "w").write(above)
    buf = io.StringIO()
    P.run(f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: print(m, file=buf))
    first = open(md).read()
    assert first.startswith(above.rstrip("\n") + "\n\n" + P.HEADING) and first.count(P.HEADING) == 1
    P.run(f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: None)
    assert open(md).read() == first
    open(md, "a").write("\n## A later section\n\nkept\n")
    P.run(f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: None)
    final = open(md).read()
    assert final.count(P.HEADING) == 1 and final.endswith("## A later section\n\nkept\n") and final.startswith(above.rstrip("\n"))
    assert "appended to:" in buf.getvalue()


def test_output_has_the_required_numbers_and_no_sentence_text():
    f = files()
    md = os.path.join(f["d"], "r.md")
    buf = io.StringIO()
    P.run(f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: print(m, file=buf))
    text = open(md).read() + buf.getvalue()
    assert "secret" not in text and "sentence text" not in text.replace("no sentence text", "")
    assert "| 2022 | 3 | 10 | 4.0 |" in text and ".0 | 3 | 10" not in text.replace("| 2022 | 3 | 10 | 4.0 |", "")  # counts print as integers
    for part in ("### (a) All companies", "### (b) Fixed panel", "median per company", "Change in the concrete share, 2022 to 2026",
                 "Company-level bootstrap", "2,000 resamples", "seed 0", "before routing", "after routing", "SIC 6189", "cik join: 100.0%"):
        assert part in text, part


def test_the_existing_code_and_outputs_are_not_imported_or_changed():
    src = open("src/analysis/panel_check.py").read()
    assert "student_route" not in src.replace("student_routing.md", "").replace("student_route_summary", "") and "import teacher" not in src


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
