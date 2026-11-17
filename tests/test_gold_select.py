"""Tests for src/classify/gold_select.py on synthetic data only (no real labels). Run: python tests/test_gold_select.py"""
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
import pandas as pd

import gold_select as G


def synth(n=120):
    rows = []
    for i in range(1, n + 1):
        rows.append({"id": i, "cik": str(1000 + i % 40), "section": ["Business", "MD&A", "Risk Factors"][i % 3],
                     "sentence": f"synthetic sentence number {i}", "label": ["concrete", "vague", "risk"][i % 3],
                     "notes": "source=human_adjudicated" if i % 17 == 0 else ("source=claude_only" if i % 2 else "")})
    return pd.DataFrame(rows)


def test_same_seed_same_selection_and_other_seed_differs():
    pool, _ = G.build_pool(synth(), set())
    a, ka = G.select(pool, seed=1)
    b, kb = G.select(pool, seed=1)
    c, kc = G.select(pool, seed=2)
    assert a.equals(b) and ka.equals(kb)
    assert list(ka["eval_id"]) != list(kc["eval_id"])


def test_excluded_ids_never_appear_and_sections_are_right():
    owner = {5, 8, 11, 14, 20, 23}
    df = synth()
    pool, counts = G.build_pool(df, owner)
    forbidden = set(G.FEWSHOT_IDS) | set(G.EXPOSED_IDS) | owner | set(df[df["notes"] == "source=human_adjudicated"]["id"])
    assert not (set(pool["id"]) & forbidden)
    assert set(pool["section"]) <= set(G.SECTIONS)
    assert counts["section_pool"] == len(df[df["section"].isin(G.SECTIONS)])
    for seed in range(5):
        _, key = G.select(pool, seed=seed)
        assert not (set(key["eval_id"]) & forbidden)


def test_exclusion_reasons_are_counted_once():
    df = synth()
    pool, counts = G.build_pool(df, {2})
    total_dropped = counts["section_pool"] - len(pool)
    assert total_dropped == counts["fewshot_ids"] + counts["exposed_ids"] + counts["owner_label_possible"]


def test_sheet_shape_shuffle_and_key_alignment():
    df = synth()
    pool, _ = G.build_pool(df, set())
    sheet, key = G.select(pool, seed=3, n=54)
    assert len(sheet) == len(key) == 54 and list(sheet["gold_id"]) == list(range(1, 55))
    assert list(sheet.columns) == G.SHEET_COLS and list(key.columns) == G.KEY_COLS
    assert (sheet["label"] == "").all() and (sheet["note"] == "").all()
    assert list(key["eval_id"]) != sorted(key["eval_id"])  # shuffled, not in id order
    assert len(set(key["eval_id"])) == 54
    by_id = df.set_index("id")
    for gid, eid, sent in zip(sheet["gold_id"], key["eval_id"], sheet["sentence"]):
        assert by_id.loc[eid, "sentence"] == sent
    assert "label" not in sheet.columns or (sheet["label"] == "").all()  # no existing label leaks into the sheet


def test_small_pool_stops_and_n_is_min_of_target_and_pool():
    df = synth(150)
    pool, _ = G.build_pool(df, set())
    small = pool.iloc[:49]
    try:
        G.select(small)
        raise AssertionError("expected SystemExit")
    except SystemExit as e:
        assert "STOP" in str(e)
    sheet, _ = G.select(pool.iloc[:52])
    assert len(sheet) == 52


def test_files_are_written_without_labels_in_the_sheet():
    pool, _ = G.build_pool(synth(), set())
    sheet, key = G.select(pool, seed=4)
    with tempfile.TemporaryDirectory() as d:
        p1, p2 = G.write_files(sheet, key, d)
        s = pd.read_csv(p1, keep_default_na=False)
        k = pd.read_csv(p2, keep_default_na=False)
        assert list(s.columns) == G.SHEET_COLS and list(k.columns) == G.KEY_COLS
        assert len(G.sha256(p1)) == 64 and os.path.exists(p2)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
