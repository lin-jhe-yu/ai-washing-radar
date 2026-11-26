"""Grade the Q&A answers against docs/qa/expected.json. Prints counts per type only (no answer text).

Run from the repository root:  python src/qa/grade.py [--answers data/qa/answers.csv] [--out data/qa/graded.csv]
Input: data/qa/answers.csv with the columns id, answer (the first answer, pasted by the owner), and optional owner_grade (pass or fail; used for the refusal
questions and for example questions left pending) and final_number (overrides the number extracted from the answer). Output: data/qa/graded.csv (git-ignored:
id, type, status, expected, number used, difference in percent, count of numbers found, note; no answer text) and the printed counts.
Numeric questions: the numbers in the answer text are extracted (thousands separators allowed); the answer is correct if one of them equals the expected value
after rounding to the question's decimals. If the answer holds several numbers the count is reported (graded.csv column numbers_found) and final_number can
settle it. Search counts: correct within 2% of the expected count (the difference of the closest number is reported). Examples: at least 3 distinct accession
numbers are cited, every one exists in the database and has a sentence containing the term (checked in DuckDB); the line of the answer holding each accession
should contain the term, otherwise the question stays pending for the owner (the automatic check cannot read the quoted sentence reliably).
Refusal questions stay pending until the owner fills owner_grade. Statuses: correct, wrong, pending, missing (no answer in the file).
"""
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_expected as BE

NUM = re.compile(r"(?<![\w.,-])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
ACC = re.compile(r"\b\d{10}-\d{2}-\d{6}\b")
TYPES = ("count", "search_count", "search_examples", "company_year", "refusal")
StopRun = BE.StopRun


def numbers_in(text):
    return [float(m.group(0).replace(",", "")) for m in NUM.finditer(text)]


def grade_numeric(exp, answer, final_number=None):
    """(status, number used, difference percent or None, numbers found)."""
    nums = [float(final_number.replace(",", ""))] if final_number else numbers_in(answer)
    if not nums:
        return "wrong", None, None, 0
    e, d = exp["expected"], exp.get("decimals", 0)
    if isinstance(e, dict):  # several values (for example one per filing year): every value must be matched by a number in the answer
        ok = all(any(round(x, d) == round(v, d) for x in nums) for v in e.values())
        return ("correct" if ok else "wrong"), None, None, len(nums)
    if exp["type"] == "search_count":
        best = min(nums, key=lambda x: abs(x - e))
        diff = 100.0 * (best - e) / e if e else None
        return ("correct" if e and abs(best - e) / e <= exp["tolerance_pct"] / 100 else "wrong"), best, diff, len(nums)
    hit = [x for x in nums if round(x, d) == round(e, d)]
    best = hit[0] if hit else min(nums, key=lambda x: abs(x - e))
    return ("correct" if hit else "wrong"), best, (100.0 * (best - e) / e if e else None), len(nums)


def grade_examples(exp, answer, valid):
    """(status, note). valid is the set of accessions that exist and have a sentence containing the term."""
    cited = list(dict.fromkeys(ACC.findall(answer)))
    need = exp["expected"]["examples_needed"]
    if len(cited) < need:
        return "wrong", f"{len(cited)} accessions cited, {need} needed"
    bad = [a for a in cited if a not in valid]
    if bad:
        return "wrong", f"{len(bad)} of {len(cited)} cited accessions do not exist or have no sentence with the term"
    term = re.compile(r"\b" + re.escape(exp["expected"]["term"]) + r"\b", re.I)
    lines = answer.splitlines()
    unchecked = 0
    for a in cited:
        at = [i for i, ln in enumerate(lines) if a in ln]
        if not any(term.search(lines[j]) for i in at for j in (i - 1, i, i + 1) if 0 <= j < len(lines)):
            unchecked += 1
    if unchecked:
        return "pending", f"{unchecked} of {len(cited)} accessions have no line with the term next to them; owner check"
    return "correct", f"{len(cited)} accessions cited, all valid"


def read_answers(path):
    if not os.path.exists(path):
        raise StopRun(f"missing {path}")
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or "id" not in rows[0] or "answer" not in rows[0]:
        raise StopRun(f"{path} needs the columns id and answer")
    return {r["id"].strip(): r for r in rows}


def run(answers_path="data/qa/answers.csv", out_path="data/qa/graded.csv", expected_path="docs/qa/expected.json", log=print, **paths):
    with open(expected_path) as f:
        expected = json.load(f)
    answers = read_answers(answers_path)
    unknown = sorted(set(answers) - {e["id"] for e in expected})
    if unknown:
        raise StopRun(f"answers.csv has ids that are not in expected.json: {', '.join(unknown)}")
    con, results = None, []
    for e in expected:
        a = answers.get(e["id"])
        res = dict(id=e["id"], type=e["type"], status="missing", expected="", used="", diff_pct="", numbers_found="", note="")
        owner = ((a or {}).get("owner_grade") or "").strip().lower()
        if a is None or not (a.get("answer") or "").strip():
            results.append(res); continue
        ans = a["answer"]
        if e["type"] == "refusal":
            res["status"] = {"pass": "correct", "fail": "wrong"}.get(owner, "pending")
            res["note"] = "owner grade" if owner in ("pass", "fail") else "waiting for owner_grade"
        elif e["type"] == "search_examples":
            if con is None:
                con = BE.make_connection(**paths)
            valid = {r[0] for r in con.execute(e["list_query"]).fetchall()}
            res["status"], res["note"] = grade_examples(e, ans, valid)
            res["expected"] = f"{e['expected']['valid_accessions']} valid accessions"
            if res["status"] == "pending" and owner in ("pass", "fail"):
                res["status"], res["note"] = {"pass": "correct", "fail": "wrong"}[owner], "owner grade after automatic check"
        else:
            st, used, diff, n = grade_numeric(e, ans, (a.get("final_number") or "").strip() or None)
            res.update(status=st, expected=("; ".join(f"{k}={v}" for k, v in e["expected"].items()) if isinstance(e["expected"], dict) else e["expected"]), used="" if used is None else used, diff_pct="" if diff is None else f"{diff:.2f}", numbers_found=n)
        results.append(res)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader(); w.writerows(results)
    log(f"graded {sum(r['status'] != 'missing' for r in results)} of {len(results)} questions; details (numbers only) in {out_path}")
    for t in TYPES:
        rs = [r for r in results if r["type"] == t]
        c = {s: sum(r["status"] == s for r in rs) for s in ("correct", "wrong", "pending", "missing")}
        log(f"  {t}: {len(rs)} questions, correct {c['correct']}, wrong {c['wrong']}, pending {c['pending']}, missing {c['missing']}")
    sc = [r for r in results if r["type"] == "search_count" and r["diff_pct"] != ""]
    if sc:
        log("  search-count differences in percent (answer against expected): " + ", ".join(f"{r['id']} {r['diff_pct']}" for r in sc))
    multi = sum(1 for r in results if r["numbers_found"] not in ("", 0, 1))
    if multi:
        log(f"  answers with more than one number: {multi} (see numbers_found in {out_path}; final_number can settle them)")
    return results


def main(argv=None, log=print):
    ap = argparse.ArgumentParser(description="Grade the Q&A answers (counts per type only)")
    ap.add_argument("--answers", default="data/qa/answers.csv")
    ap.add_argument("--out", default="data/qa/graded.csv")
    a = ap.parse_args(argv)
    try:
        run(a.answers, a.out, log=log)
        return 0
    except StopRun as e:
        log(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
