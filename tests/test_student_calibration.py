"""Tests for src/classify/student_calibration.py with a fake encoder and synthetic labels only: no model, no network, never touches data/.
Run from the repo root: python tests/test_student_calibration.py (or pytest)."""
import contextlib
import io
import json
import os
import sys

sys.path.insert(0, "src/classify")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

import student_calibration as C
import test_student_apply as TA
import test_student as TS_

CLASSES = ["concrete", "risk", "vague"]
PMAX = [0.45, 0.45, 0.55, 0.55, 0.65, 0.65, 0.75, 0.75, 0.85, 0.85, 0.95, 0.95]
CORRECT = [1, 0, 1, 1, 0, 0, 1, 1, 1, 0, 1, 1]


def example():
    """12 evaluation rows with hand-chosen maximum probabilities and correctness; gold = rows 0 and 2."""
    pred_idx = [i % 3 for i in range(12)]
    proba = np.zeros((12, 3))
    for i, (k, p) in enumerate(zip(pred_idx, PMAX)):
        proba[i, :] = (1 - p) / 2
        proba[i, k] = p
    pred = [CLASSES[k] for k in pred_idx]
    truth = [pred[i] if CORRECT[i] else CLASSES[(pred_idx[i] + 1) % 3] for i in range(12)]
    ev = pd.DataFrame({"id": [100 + i for i in range(12)], "cik": [str(i % 4) for i in range(12)],
                       "section": ["Business", "Risk Factors"] * 6, "label": truth})
    owner = [pred[0], CLASSES[(pred_idx[2] + 1) % 3]]  # row 0 right, row 2 wrong (against the student)
    gold = pd.DataFrame({"eval_id": [100, 102], "owner_label": owner, "cik": ["0", "2"]})
    gem = {100 + i: truth[i] for i in range(12)}  # a perfect Gemini, except one invalid output
    gem[104] = C.INVALID
    return ev, proba, gold, gem, pred, truth


def test_bins_counts_accuracy_and_ece_on_a_hand_made_example():
    ev, proba, gold, gem, pred, truth = example()
    assert list(C.bin_index([0.49, 0.5, 0.599, 0.6, 0.7, 0.8, 0.9, 1.0])) == [0, 1, 1, 2, 3, 4, 5, 5]
    r = C.analyse(ev, proba, CLASSES, gold, gem)
    all_rows, ng = r["calibration"]["234"], r["calibration"]["180"]
    assert r["n"] == {"234": 12, "180": 10}
    assert [x["n"] for x in all_rows["rows"]] == [2] * 6
    assert [x["accuracy"] for x in all_rows["rows"]] == [0.5, 1.0, 0.0, 1.0, 0.5, 1.0]
    assert abs(all_rows["ece"] - 0.3) < 1e-9  # (1/6) * (0.05 + 0.45 + 0.65 + 0.25 + 0.35 + 0.05)
    # the non-gold set drops rows 0 and 2 (the gold rows, by id)
    assert [x["n"] for x in ng["rows"]] == [1, 1, 2, 2, 2, 2]
    assert [x["accuracy"] for x in ng["rows"]] == [0.0, 1.0, 0.0, 1.0, 0.5, 1.0]
    assert abs(ng["ece"] - 0.35) < 1e-9
    assert abs(all_rows["rows"][0]["confidence"] - 0.45) < 1e-9
    empty = C.calibration_table([], [])
    assert empty["ece"] is None and all(x["n"] == 0 and x["accuracy"] is None for x in empty["rows"])


def test_routing_replaces_exactly_the_sentences_below_the_threshold():
    student = np.array(["a", "b", "c", "d", "e"], dtype=object)
    gem = np.array(["X", "Y", C.INVALID, "W", "V"], dtype=object)
    pmax = np.array([0.45, 0.55, 0.45, 0.65, 0.95])
    lab, routed, replaced, invalid = C.route(student, gem, pmax, 0.6)
    assert list(lab) == ["X", "Y", "c", "d", "e"] and list(routed) == [True, True, True, False, False]
    assert replaced == 2 and invalid == 1  # the invalid Gemini output keeps the student label and is counted
    lab, routed, replaced, invalid = C.route(student, gem, pmax, 0.5)
    assert list(lab) == ["X", "b", "c", "d", "e"] and routed.sum() == 2 and replaced == 1 and invalid == 1
    lab, routed, _, _ = C.route(student, gem, pmax, 0.3)
    assert list(lab) == list(student) and routed.sum() == 0
    # in analyse: the macro-F1 after routing equals an independent computation, on the 180 (gold rows removed)
    ev, proba, gold, g, pred, truth = example()
    r = C.analyse(ev, proba, CLASSES, gold, g)
    keep = [i for i in range(12) if i not in (0, 2)]
    pmx = np.array(PMAX)
    for row in r["routing"]["180"]:
        t = row["threshold"]
        lab = []
        for i in keep:
            use = pmx[i] < t and g[100 + i] != C.INVALID
            lab.append(g[100 + i] if use else pred[i])
        want = f1_score([truth[i] for i in keep], lab, labels=CLASSES, average="macro", zero_division=0)
        assert abs(row["macro_f1"] - want) < 1e-12
        assert row["routed"] == int(sum(pmx[i] < t for i in keep)) and row["replaced"] + row["invalid_kept"] == row["routed"]
    # the 234 simulation covers all 12 rows
    assert r["routing"]["234"][2]["routed"] == int(sum(p < 0.7 for p in PMAX))


def test_gold_appears_only_in_the_two_bin_summary():
    ev, proba, gold, gem, pred, truth = example()
    base = C.analyse(ev, proba, CLASSES, gold, gem)
    flipped = gold.copy()
    flipped["owner_label"] = ["risk", "risk"]  # both wrong against the student (it predicts concrete and vague there)
    other = C.analyse(ev, proba, CLASSES, flipped, gem)
    for k in ("calibration", "routing", "reference", "cost", "n"):
        assert base[k] == other[k], k  # no gold label reaches any other table
    assert base["gold"] != other["gold"] and base["gold"]["n"] == 2
    assert [b["n"] for b in base["gold"]["bins"]] == [2, 0] and base["gold"]["bins"][0]["accuracy"] == 0.5 and base["gold"]["bins"][1]["accuracy"] is None
    assert [b["bin"] for b in base["gold"]["bins"]] == ["below 0.7", "at least 0.7"]
    # a gold row labeled not_ai leaves the gold summary but still leaves the 180 (the non-gold set is defined by the sheet's ids)
    g3 = gold.copy()
    g3.loc[0, "owner_label"] = "not_ai"
    r3 = C.analyse(ev, proba, CLASSES, g3, gem)
    assert r3["gold"]["n"] == 1 and r3["n"]["180"] == 10 and r3["calibration"] == base["calibration"]


def test_cost_table_is_plain_arithmetic():
    ev, proba, gold, gem, pred, truth = example()
    r = C.analyse(ev, proba, CLASSES, gold, gem)
    c = {x["threshold"]: x for x in r["cost"]}
    assert abs(c[0.5]["share_all"] - 2 / 12) < 1e-12 and abs(c[0.5]["usd_all"] - 2 / 12 * 145414 * 0.000714) < 1e-9
    bm = ev["section"].isin(["Business", "MD&A"]).to_numpy()
    want = float((np.array(PMAX)[bm] < 0.7).mean())
    assert abs(c[0.7]["share_bm"] - want) < 1e-12 and abs(c[0.7]["usd_bm"] - want * 64451 * 0.000714) < 1e-9 and c[0.7]["n_bm"] == 6


def extended_world():
    w = TA.setup()
    ev = pd.read_csv(w["eval"])
    extra = pd.DataFrame({"id": [300 + i for i in range(40)], "accession": "x", "cik": [str(20 + i % 7) for i in range(40)], "company": "c",
                          "year": 2023, "section": ["Business", "Risk Factors"] * 20,
                          "sentence": [f"extrasentence{i} " + " ".join(f"k{(i * 31 + j * 7919) % 100003}w" for j in range(10)) for i in range(40)],
                          "label": ["vague", "concrete", "risk", "risk"] * 10, "notes": ""})
    pd.concat([ev, extra], ignore_index=True).to_csv(w["eval"], index=False)
    return w, pd.concat([ev, extra], ignore_index=True)


def go(w, ev, enc=None, out=None, **kw):
    enc = enc or TA.Fake()
    enc.label_of = w["labels"]
    gem = {int(i): ("concrete", "vague", "risk")[int(i) % 3] for i in ev["id"]}
    buf = io.StringIO()
    out = out or os.path.join(w["d"], "cal.md")
    res = C.run(ext_json=w["ext"], teacher_dir=w["out"], root=w["d"], eval_path=w["eval"], sheet_path=w["sheet"], key_path=w["key"],
                emb_cache_dir=w["emb"], loader=lambda name: enc, out_path=out, gem=gem, check_hash=None,
                log=lambda m: print(m, file=buf), **kw)
    return res, buf.getvalue(), out


def test_run_end_to_end_writes_the_report_without_sentence_text():
    w, ev = extended_world()
    res, log, out = go(w, ev)
    text = open(out).read()
    assert res["n"] == {"234": 94, "180": 40}  # 54 gold rows removed from the 94 synthetic evaluation rows
    sent = C.TS.load_sentences(w["d"])
    for t in list(sent["sentence"].head(60)) + list(ev["sentence"]):
        assert t not in text and t not in log
    for k in ("trainsent", "evalsentence", "extrasentence", "synthetic", "hf_"):
        assert k not in text
    for part in ("Descriptive only", "No routing rule is adopted", "mostly AI labels", "bins are tiny", "REPORT ONLY", "(b) Expected calibration error",
                 "(d) Routing simulation", "(e) Cost of routing", "below 0.7", "at least 0.7", "E, arithmetic only", "fake/selected-model"):
        assert part in text, part
    assert text.count("| below 0.5 |") == 2 and "0.000714" in text and "145,414" in text and "64,451" in text
    # gold bins are in section (c) only
    after_c = text.split("## (c)")[1].split("## (d)")[0]
    assert "against the owner labels" in after_c and "owner labels" not in text.split("## (d)")[1].split("## (e)")[0].replace("Gold labels are not used here", "")


def test_run_stops_without_the_selection_file_and_on_a_leak():
    w, ev = extended_world()
    os.remove(w["ext"])
    try:
        go(w, ev)
    except C.StopRun as e:
        assert "never hard-coded" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(os.path.join(w["d"], "cal.md"))
    w2, ev2 = extended_world()
    ids = pd.read_csv(C.TS.ids_path(1, w2["out"]), dtype=str)
    sent = C.TS.load_sentences(w2["d"])
    e = pd.read_csv(w2["eval"])
    e.loc[5, "sentence"] = sent[sent["sid"] == ids["sid"].iloc[0]]["sentence"].iloc[0]
    e.to_csv(w2["eval"], index=False)
    try:
        go(w2, e)
    except AssertionError as ex:
        assert "LEAK" in str(ex)
    else:
        raise AssertionError("must fire")


def test_the_registered_student_is_reused_not_changed():
    import inspect
    src = open("src/classify/student_calibration.py").read()
    assert "SA.train_student" in src and "S.assert_no_eval_in_train" in src and "SA.selected_encoder" in src
    assert "LogisticRegression" not in src and "Alibaba" not in src.split('"""', 2)[2] and "google/embeddinggemma" not in src.split('"""', 2)[2]
    assert inspect.signature(C.run).parameters["loader"].default is C.SE.load_encoder
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert C.main.__name__ == "main"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
