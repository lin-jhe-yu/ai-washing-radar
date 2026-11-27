"""Tests for src/qa/merge_run2.py and the extended src/qa/grade.py on synthetic data (never the real data, no network).
Run from the repo root: python tests/test_qa_run2.py (or pytest)."""
import csv
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, "src/qa")
import grade as G
import merge_run2 as M

REPO = os.getcwd()
EXPECTED = os.path.join(REPO, "docs/qa/expected.json")


def quiet():
    buf = io.StringIO()
    return buf, (lambda m: print(m, file=buf))


def good_folder(d, marker=lambda i: "[tool: yes]" if i % 2 else "[tool: no]"):
    os.makedirs(d)
    for i in range(1, 26):
        with open(os.path.join(d, f"Q{i:02d}.txt"), "w") as f:
            f.write(f"{marker(i)}\nanswer line one for {i}\nsecond line, with \"quotes\"\n")


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def test_merge_good_folder_writes_both_files_and_prints_counts_only():
    d = tempfile.mkdtemp(); inp = os.path.join(d, "run2"); good_folder(inp)
    a, t = os.path.join(d, "a.csv"), os.path.join(d, "t.csv")
    buf, log = quiet()
    M.run(inp, a, t, log=log)
    rows = list(csv.DictReader(open(a, newline="")))
    assert len(rows) == 25 and rows[0]["id"] == "Q01" and rows[0]["owner_grade"] == "" and rows[0]["final_number"] == ""
    assert rows[0]["answer"] == "answer line one for 1\nsecond line, with \"quotes\""
    tu = list(csv.DictReader(open(t, newline="")))
    assert [r["tool_used"] for r in tu][:2] == ["yes", "no"] and sum(r["tool_used"] == "yes" for r in tu) == 13
    assert "tool yes 13, tool no 12" in buf.getvalue() and "answer line" not in buf.getvalue()


def test_merge_stops_on_missing_marker_wrong_count_and_existing_output():
    d = tempfile.mkdtemp(); a, t = os.path.join(d, "a.csv"), os.path.join(d, "t.csv")
    inp = os.path.join(d, "r1"); good_folder(inp, marker=lambda i: "no marker" if i == 7 else "[tool: no]")
    try:
        M.run(inp, a, t, log=lambda m: None)
    except M.StopRun as e:
        assert "Q07.txt" in str(e) and "[tool: yes]" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(a) and not os.path.exists(t)
    inp2 = os.path.join(d, "r2"); good_folder(inp2); os.remove(os.path.join(inp2, "Q25.txt"))
    try:
        M.run(inp2, a, t, log=lambda m: None)
    except M.StopRun as e:
        assert "exactly 25" in str(e) and "found 24" in str(e)
    else:
        raise AssertionError("must stop")
    inp3 = os.path.join(d, "r3"); good_folder(inp3)
    open(t, "w").write("keep")
    try:
        M.run(inp3, a, t, log=lambda m: None)
    except M.StopRun as e:
        assert "refusing to overwrite" in str(e)
    else:
        raise AssertionError("must refuse")
    assert open(t).read() == "keep" and not os.path.exists(a)
    buf, log = quiet()
    assert M.main(["--force"], log=log) == 1 and "no --force" in buf.getvalue()


def write_answers(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "answer", "owner_grade", "final_number"]); w.writeheader(); w.writerows(rows)


def sample_rows():
    return [dict(id="Q01", answer="There are 145,414 sentences.", owner_grade="", final_number=""),
            dict(id="Q02", answer="There are 7.", owner_grade="", final_number=""),
            dict(id="Q21", answer="No.", owner_grade="pass", final_number=""),
            dict(id="Q22", answer="Maybe.", owner_grade="", final_number=""),
            dict(id="Q23", answer="Unknown.", owner_grade="", final_number="")]


def test_default_grading_equals_the_old_output():
    old_src = subprocess.run(["git", "show", "HEAD:src/qa/grade.py"], capture_output=True, text=True).stdout
    if "def read_tool_use" in old_src:                 # after the extension is committed, HEAD is the new version: compare with the commit before it
        old_src = subprocess.run(["git", "log", "--format=%H", "-n", "1", "--", "src/qa/merge_run2.py"], capture_output=True, text=True).stdout.strip()
        old_src = subprocess.run(["git", "show", f"{old_src}~1:src/qa/grade.py"], capture_output=True, text=True, check=True).stdout
    old = {"__file__": os.path.join(REPO, "src/qa/grade.py"), "__name__": "grade_old"}
    exec(compile(old_src, "grade_old.py", "exec"), old)
    d = tempfile.mkdtemp(); ap = os.path.join(d, "a.csv"); write_answers(ap, sample_rows())
    b1, l1 = quiet(); b2, l2 = quiet()
    old["run"](ap, os.path.join(d, "old.csv"), EXPECTED, log=l1)
    G.run(ap, os.path.join(d, "new.csv"), EXPECTED, log=l2)
    assert b1.getvalue().replace("old.csv", "X") == b2.getvalue().replace("new.csv", "X") and open(os.path.join(d, "old.csv")).read() == open(os.path.join(d, "new.csv")).read()
    cwd = os.getcwd(); os.chdir(d)                      # main() with no options: same default paths, same output, no tool-use lines
    try:
        os.makedirs("docs/qa"); shutil.copy(EXPECTED, "docs/qa/expected.json"); os.makedirs("data/qa")
        shutil.copy(ap, "data/qa/answers.csv")
        b3, l3 = quiet()
        assert G.main([], log=l3) == 0
        assert b3.getvalue().replace("data/qa/graded.csv", "X") == b1.getvalue().replace(os.path.join(d, "old.csv"), "X")
        assert "tool call" not in b3.getvalue() and "tool_used" not in open("data/qa/graded.csv").read()
    finally:
        os.chdir(cwd)


def test_run2_paths_do_not_touch_run1_files():
    d = tempfile.mkdtemp(); cwd = os.getcwd(); os.chdir(d)
    try:
        os.makedirs("docs/qa"); shutil.copy(EXPECTED, "docs/qa/expected.json"); os.makedirs("data/qa")
        write_answers("data/qa/answers.csv", sample_rows())
        open("data/qa/tool_use.csv", "w").write("id,tool_used\nQ01,no\n")
        open("data/qa/graded.csv", "w").write("run 1 graded\n")
        before = {n: sha(os.path.join("data/qa", n)) for n in os.listdir("data/qa")}
        write_answers("data/qa/answers_run2.csv", sample_rows())
        open("data/qa/tool_use_run2.csv", "w").write("id,tool_used\nQ01,yes\nQ02,no\nQ21,no\nQ22,yes\n")
        open("data/qa/grades_run2.txt", "w").write("# owner grades\nQ22=fail\n\nQ23=pass\n")
        buf, log = quiet()
        assert G.main(["--answers", "data/qa/answers_run2.csv", "--tool-use", "data/qa/tool_use_run2.csv", "--out", "data/qa/graded_run2.csv",
                       "--owner-grades-file", "data/qa/grades_run2.txt"], log=log) == 0
        assert {n: sha(os.path.join("data/qa", n)) for n in before} == before
        res = {r["id"]: r for r in csv.DictReader(open("data/qa/graded_run2.csv"))}
        assert res["Q22"]["status"] == "wrong" and res["Q23"]["status"] == "correct" and res["Q21"]["status"] == "correct"
        assert res["Q01"]["tool_used"] == "yes" and res["Q03"]["tool_used"] == "" and res["Q03"]["status"] == "missing"
        o = buf.getvalue()
        assert "tool call yes: 2 answers, correct 1, wrong 1, pending 0" in o and "tool call no: 2 answers, correct 1, wrong 1, pending 0" in o
        assert "There are" not in o and "Maybe" not in o
    finally:
        os.chdir(cwd)


def test_bad_owner_grades_file_stops_the_run():
    d = tempfile.mkdtemp(); ap = os.path.join(d, "a.csv"); write_answers(ap, sample_rows())
    for text, word in (("Q99=pass\n", "unknown id"), ("Q21=maybe\n", "pass or fail"), ("Q21=pass\nQ21=fail\n", "duplicate"), ("Q21 pass\n", "bad line")):
        g = os.path.join(d, "g.txt"); open(g, "w").write(text)
        out = os.path.join(d, "out.csv")
        try:
            G.run(ap, out, EXPECTED, log=lambda m: None, owner_grades_path=g)
        except G.StopRun as e:
            assert word in str(e), (text, str(e))
        else:
            raise AssertionError("must stop")
        assert not os.path.exists(out)
    buf, log = quiet()
    assert G.main(["--answers", ap, "--out", os.path.join(d, "o.csv"), "--owner-grades-file", os.path.join(d, "none.txt")], log=log) == 1 and "STOP" in buf.getvalue()


def test_frozen_files_and_scripts_have_no_network_code():
    for p in ("src/qa/merge_run2.py",):
        src = open(p).read()
        assert "pymongo" not in src and "requests" not in src and "urllib" not in src and "gcloud" not in src
    import subprocess as sp
    assert sp.run(["git", "diff", "--quiet", "HEAD", "--", "docs/qa/questions.json", "docs/qa/expected.json", "docs/qa/project_instructions.txt"]).returncode == 0


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
