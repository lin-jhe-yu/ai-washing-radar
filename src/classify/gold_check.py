"""Mechanical format check and sha256 freeze of the owner's gold labels.

Reads only the columns gold_id, label and note (never the sentence text) and never modifies the sheet.
No label is compared with any other label here. Prints counts and the ids of problem rows only.
Usage: python src/classify/gold_check.py [path]   (default data/gold/gold_sheet.csv; exit code 1 on any problem)
"""
import hashlib
import sys
from collections import Counter

import pandas as pd

DEFAULT_PATH = "data/gold/gold_sheet.csv"
EXPECTED_ROWS = 54  # pre-registered size
LABELS = ("concrete", "vague", "risk", "not_ai")
ID_COL = "gold_id"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sheet(path, expected_rows=EXPECTED_ROWS):
    """Return a dict with counts and problem ids. Reads only gold_id, label, note, as strings (blank stays blank)."""
    df = pd.read_csv(path, usecols=[ID_COL, "label", "note"], dtype=str, keep_default_na=False)
    ids = df[ID_COL].tolist()
    problems = {"row_count": None, "duplicate_ids": [], "blank": [], "leading_trailing_space": [],
                "wrong_case": [], "wrong_value": []}
    if len(df) != expected_rows:
        problems["row_count"] = len(df)
    counts = Counter(ids)
    problems["duplicate_ids"] = sorted(i for i, c in counts.items() if c > 1)
    label_counts = Counter()
    for gid, lab in zip(ids, df["label"]):
        if lab == "":
            problems["blank"].append(gid)
        elif lab.strip() == "":
            problems["blank"].append(gid)  # whitespace only
            problems["leading_trailing_space"].append(gid)
        elif lab in LABELS:
            label_counts[lab] += 1
        elif lab != lab.strip():
            problems["leading_trailing_space"].append(gid)
        elif lab.lower() in LABELS:
            problems["wrong_case"].append(gid)
        else:
            problems["wrong_value"].append(gid)
    notes = df["note"]
    result = {
        "rows": len(df),
        "label_counts": {k: label_counts.get(k, 0) for k in LABELS},
        "unsure_notes": int(notes.str.contains("unsure", regex=False).sum()),
        "changed_from_notes": int(notes.str.startswith("changed from").sum()),
        "problems": problems,
        "sha256": sha256_file(path),
    }
    result["ok"] = not (problems["row_count"] is not None or any(problems[k] for k in
                        ("duplicate_ids", "blank", "leading_trailing_space", "wrong_case", "wrong_value")))
    return result


def main(argv):
    path = argv[1] if len(argv) > 1 else DEFAULT_PATH
    r = check_sheet(path)
    p = r["problems"]
    print(f"rows: {r['rows']} (expected {EXPECTED_ROWS})")
    for k in ("duplicate_ids", "blank", "leading_trailing_space", "wrong_case", "wrong_value"):
        print(f"{k}: {p[k] if p[k] else 'none'}")
    print("label counts: " + ", ".join(f"{k}={v}" for k, v in r["label_counts"].items()))
    print(f"notes containing 'unsure': {r['unsure_notes']}")
    print(f"notes starting with 'changed from': {r['changed_from_notes']}")
    print(f"sha256: {r['sha256']}")
    print("GOLD CHECK " + ("PASS" if r["ok"] else "FAIL"))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
