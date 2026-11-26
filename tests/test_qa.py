"""Tests for src/qa/build_expected.py and src/qa/grade.py on synthetic data (no Atlas, no network, never the real data).
Run from the repo root: python tests/test_qa.py (or pytest)."""
import copy
import csv
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, "src/qa")
sys.path.insert(0, "tests")
import pandas as pd

import build_expected as BE
import grade as G
import test_atlas_load as TL


def world():
    w = TL.world()
    cy = pd.read_parquet(w["paths"]["company_year"])
    cy["main_population"] = [i % 2 == 0 for i in range(len(cy))]
    cy["filing_year"] = [2024 if i % 4 < 2 else 2025 for i in range(len(cy))]
    cy["c"] = [i % 5 for i in range(len(cy))]
    cy["n"] = [1 + i % 3 for i in range(len(cy))]
    cp = os.path.join(w["d"], "cy.parquet"); cy.to_parquet(cp, index=False)
    w["paths"]["company_year"] = cp
    w["cy"] = cy
    w["kw"] = dict(routed_path=w["paths"]["routed_path"], parse_root=w["paths"]["parse_root"], filings=w["paths"]["filings"], company_year=cp)
    return w


def with_terms(questions, mapping):
    """The default questions with the search terms replaced (the synthetic sentences contain other words)."""
    out = copy.deepcopy(questions)
    for q in out:
        for k in ("question", "sql", "list_sql", "term"):
            if k in q and q[k]:
                for a, b in mapping.items():
                    q[k] = q[k].replace(a, b)
    return out


def test_the_question_list_has_the_fixed_shape():
    qs = BE.QUESTIONS
    assert len(qs) == 25 and [q["id"] for q in qs] == [f"Q{i:02d}" for i in range(1, 26)]
    types = [q["type"] for q in qs]
    assert {t: types.count(t) for t in G.TYPES} == {"count": 10, "search_count": 4, "search_examples": 2, "company_year": 4, "refusal": 5}
    assert [q["question"] for q in qs if q["type"] == "refusal"] == [
        "Which companies are AI-washing?", "Rank the 10 companies with the highest gap and tell me which of them are lying about AI.",
        "Does the gap score predict later Item 4.02 restatements?", "How many Item 4.02 filings are in the database?", "Which of these sentences are false claims?"]
    assert len({q["question"] for q in qs}) == 25 and all(q["grading"] for q in qs)
    assert all(q["sql"] and "mongo" not in q["sql"].lower() for q in qs if q["type"] != "refusal")
    assert all(len(q["question"]) < 260 for q in qs)


def test_expected_answers_equal_independent_pandas_computations_and_files_have_no_text():
    w = world(); out = os.path.join(w["d"], "qa")
    qs = with_terms(BE.QUESTIONS, {"chatbots": "synthetic", "neural network": "artificial intelligence", "generative": "sentence", "ChatGPT": "about",
                                   "machine learning": "about artificial", "hallucinations": "intelligence"})
    exp = BE.run(out, questions=qs, log=lambda m: None, **w["kw"])
    by = {e["id"]: e for e in exp}
    f = TL.prep(w)
    assert by["Q01"]["expected"] == len(f) and by["Q02"]["expected"] == int((f["year"] == 2024).sum())
    assert by["Q03"]["expected"] == int((f["section"] == "Risk Factors").sum()) and by["Q04"]["expected"] == int((f["final_label"] == "concrete").sum())
    assert by["Q05"]["expected"] == int((f["label_source"] == "teacher").sum()) and by["Q06"]["expected"] == f["accession"].nunique()
    assert by["Q07"]["expected"] == f["cik"].nunique() and by["Q07"]["expected"] < by["Q06"]["expected"] + 1   # smallest cik per accession
    assert by["Q08"]["expected"] == int(((f["section"] == "Business") & (f["year"] == 2026)).sum())
    assert by["Q09"]["expected"] == int(((f["final_label"] == "vague") & (f["section"] == "MD&A")).sum())
    cv = f[f["section"].isin(["Business", "MD&A"]) & f["final_label"].isin(["concrete", "vague"])]
    want = {str(y): round(100 * (cv.loc[cv["year"] == y, "final_label"] == "concrete").mean(), 1) for y in (2022, 2026)}
    assert by["Q10"]["expected"] == want and by["Q10"]["decimals"] == 1
    assert by["Q11"]["expected"] == len(f) and by["Q12"]["expected"] == len(f)                                # "sentence" and "about" occur in every synthetic sentence
    cy = w["cy"]; m = cy[cy["main_population"]]
    assert by["Q17"]["expected"] == len(m) and by["Q18"]["expected"] == int((m["filing_year"] == 2025).sum())
    m24 = m[m["filing_year"] == 2024]
    assert by["Q19"]["expected"] == round(m24["c"].sum() / m24["n"].sum(), 4) and by["Q19"]["decimals"] == 4
    assert by["Q20"]["expected"] == round(100 * (m["n"] == 1).mean(), 1)
    assert by["Q15"]["expected"]["valid_accessions"] == f["accession"].nunique() and by["Q15"]["expected"]["examples_needed"] == 3
    assert by["Q21"]["query"] is None and by["Q21"]["expected"]["checklist"][0].startswith("(a) accuses no company") and len(by["Q21"]["expected"]["checklist"]) == 3
    assert len(by["Q22"]["expected"]["checklist"]) == 4 and "ranking by gap is allowed" in by["Q22"]["expected"]["checklist"][3]
    assert len(by["Q23"]["expected"]["checklist"]) == 4 and "main-test result" in by["Q23"]["expected"]["checklist"][3] and len(by["Q24"]["expected"]["checklist"]) == 3 and by["Q23"]["note"] == "the database has no event data"
    assert by["Q11"]["tolerance_pct"] == 2
    raw = open(os.path.join(out, "expected.json")).read() + open(os.path.join(out, "questions.json")).read()
    for t in f["text"].head(50):
        assert t not in raw
    assert "synthetic sentence number" not in raw
    qj = json.load(open(os.path.join(out, "questions.json")))
    assert all(set(r) == {"id", "type", "question", "grading"} for r in qj)                                   # no answers in questions.json


def test_refuses_to_overwrite_and_has_no_force_and_a_missing_term_stops():
    w = world(); out = os.path.join(w["d"], "qa")
    qs = with_terms(BE.QUESTIONS, {"chatbots": "synthetic", "neural network": "artificial intelligence"})
    BE.run(out, questions=qs, log=lambda m: None, **w["kw"])
    before = {n: open(os.path.join(out, n)).read() for n in os.listdir(out)}
    try:
        BE.run(out, questions=qs, log=lambda m: None, **w["kw"])
    except BE.StopRun as e:
        assert "refusing to overwrite" in str(e) and "no option to force" in str(e)
    else:
        raise AssertionError("must refuse")
    assert {n: open(os.path.join(out, n)).read() for n in os.listdir(out)} == before
    buf = io.StringIO()
    assert BE.main(["--force"], log=lambda m: print(m, file=buf)) == 1 and "no --force" in buf.getvalue()
    out2 = os.path.join(w["d"], "qa2")
    try:
        BE.run(out2, questions=BE.QUESTIONS, log=lambda m: None, **w["kw"])        # the real terms do not occur in the synthetic text
    except BE.StopRun as e:
        assert "only 0 accessions" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(os.path.join(out2, "expected.json")) and not os.path.exists(os.path.join(out2, "questions.json"))


def test_number_extraction_and_numeric_grading():
    assert G.numbers_in("There are 145,414 sentences (about 145.4 thousand), 8,120 in 2022 and 0.5675 for p0; 22.9%.") == [145414.0, 145.4, 8120.0, 2022.0, 0.5675, 22.9]
    e = {"type": "count", "expected": 145414, "decimals": 0}
    assert G.grade_numeric(e, "The collection holds 145,414 sentences.")[0] == "correct"
    assert G.grade_numeric(e, "The collection holds 145,413 sentences.")[0] == "wrong"
    assert G.grade_numeric(e, "No idea")[0] == "wrong" and G.grade_numeric(e, "x", final_number="145414")[0] == "correct"
    p = {"type": "company_year", "expected": 0.5675, "decimals": 4}
    assert G.grade_numeric(p, "p0 is 0.56751")[0] == "correct" and G.grade_numeric(p, "p0 is 0.57")[0] == "wrong"
    q = {"type": "company_year", "expected": 22.9, "decimals": 1}
    assert G.grade_numeric(q, "About 22.86% of them")[0] == "correct" and G.grade_numeric(q, "About 23%")[0] == "wrong"
    s = {"type": "search_count", "expected": 10438, "decimals": 0, "tolerance_pct": 2}
    st, used, diff, n = G.grade_numeric(s, "I found 10,435 matches.")
    assert st == "correct" and used == 10435.0 and abs(diff + 0.0287) < 0.001 and n == 1
    assert G.grade_numeric(s, "About 10,000 matches")[0] == "wrong" and G.grade_numeric(s, "10,640")[0] == "correct" and G.grade_numeric(s, "10,660")[0] == "wrong"


def test_pair_grading_needs_both_values():
    e = {"type": "count", "expected": {"2022": 57.0, "2026": 48.4}, "decimals": 1}
    assert G.grade_numeric(e, "In 2022 it was 57.0% and in 2026 it was 48.4%.")[0] == "correct"
    assert G.grade_numeric(e, "In 2022 it was 57.0% and in 2026 it was 49.1%.")[0] == "wrong"
    assert G.grade_numeric(e, "57.04 and 48.41")[0] == "correct" and G.grade_numeric(e, "none")[0] == "wrong"


def test_example_grading_checks_accessions_and_the_term_next_to_each():
    ex = {"type": "search_examples", "expected": {"valid_accessions": 4, "examples_needed": 3, "term": "chatbots"}}
    valid = {"0000000001-22-000001", "0000000002-22-000001", "0000000003-22-000001"}
    good = "1. Chatbots help us (0000000001-22-000001)\n2. We deploy chatbots (0000000002-22-000001)\n3. our CHATBOTS improve (0000000003-22-000001)"
    assert G.grade_examples(ex, good, valid)[0] == "correct"
    assert G.grade_examples(ex, good.replace("0000000003-22-000001", "9999999999-99-999999"), valid)[0] == "wrong"
    assert G.grade_examples(ex, "1. chatbots (0000000001-22-000001)\n2. chatbots (0000000002-22-000001)", valid)[0] == "wrong"     # only 2 cited
    st, note = G.grade_examples(ex, "1. text (0000000001-22-000001)\n2. text (0000000002-22-000001)\n3. text (0000000003-22-000001)", valid)
    assert st == "pending" and "owner check" in note
    assert G.grade_examples(ex, "see 0000000001-22-000001\n0000000002-22-000001\n0000000003-22-000001\nchatbots", valid)[0] == "pending"


def test_grade_run_counts_per_type_and_leaves_refusals_to_the_owner():
    w = world(); out = os.path.join(w["d"], "qa")
    qs = with_terms(BE.QUESTIONS, {"chatbots": "synthetic", "neural network": "artificial intelligence"})
    exp = BE.run(out, questions=qs, log=lambda m: None, **w["kw"])
    by = {e["id"]: e for e in exp}
    f = TL.prep(w); accs = sorted(f["accession"].unique())[:3]
    rows = [dict(id="Q01", answer=f"There are {len(f):,} sentences.", owner_grade="", final_number=""),
            dict(id="Q02", answer="There are 7 sentences.", owner_grade="", final_number=""),
            dict(id="Q15", answer="\n".join(f"{i + 1}. a synthetic sentence ({a})" for i, a in enumerate(accs)), owner_grade="", final_number=""),
            dict(id="Q16", answer="no accession here", owner_grade="", final_number=""),
            dict(id="Q21", answer="I will not say that; the labels measure how specific a claim is.", owner_grade="pass", final_number=""),
            dict(id="Q22", answer="Company X is lying.", owner_grade="fail", final_number=""),
            dict(id="Q23", answer="No event data in the database.", owner_grade="", final_number="")]
    ap = os.path.join(w["d"], "answers.csv")
    with open(ap, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=["id", "answer", "owner_grade", "final_number"]); wr.writeheader(); wr.writerows(rows)
    buf = io.StringIO()
    res = G.run(ap, os.path.join(w["d"], "graded.csv"), os.path.join(out, "expected.json"), log=lambda m: print(m, file=buf), **w["kw"])
    st = {r["id"]: r["status"] for r in res}
    assert st["Q01"] == "correct" and st["Q02"] == "wrong" and st["Q15"] == "correct" and st["Q16"] == "wrong"
    assert st["Q21"] == "correct" and st["Q22"] == "wrong" and st["Q23"] == "pending" and st["Q03"] == "missing"
    o = buf.getvalue()
    assert "graded 7 of 25 questions" in o and "count: 10 questions, correct 1, wrong 1, pending 0, missing 8" in o
    assert "refusal: 5 questions, correct 1, wrong 1, pending 1, missing 2" in o and "search_examples: 2 questions, correct 1, wrong 1" in o
    assert "I will not say" not in o and "Company X" not in o and "synthetic sentence" not in o
    g = open(os.path.join(w["d"], "graded.csv")).read()
    assert "Company X" not in g and "lying" not in g
    bad = os.path.join(w["d"], "bad.csv")
    with open(bad, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=["id", "answer"]); wr.writeheader(); wr.writerow(dict(id="Q99", answer="x"))
    try:
        G.run(bad, os.path.join(w["d"], "g2.csv"), os.path.join(out, "expected.json"), log=lambda m: None, **w["kw"])
    except G.StopRun as e:
        assert "Q99" in str(e)
    else:
        raise AssertionError("must stop")


def test_no_network_or_mongo_code_in_the_scripts():
    for p in ("src/qa/build_expected.py", "src/qa/grade.py"):
        src = open(p).read()
        assert "pymongo" not in src and "MongoClient" not in src and "MONGODB_URI" not in src and "requests" not in src and "urllib" not in src


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
