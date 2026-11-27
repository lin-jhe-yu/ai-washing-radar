"""Merge the run 2 answer files into the CSV files the grader reads. Counts only are printed (no answer text).

Run from the repository root:  python src/qa/merge_run2.py
Input: data/qa/run2/Q01.txt ... Q25.txt. The first line of each file is the marker "[tool: yes]" or "[tool: no]" (the visible tool-call indicator, written by
the owner); the rest of the file is the first answer. Output (both git-ignored): data/qa/answers_run2.csv (id, answer, owner_grade, final_number; the last two
are empty) and data/qa/tool_use_run2.csv (id, tool_used with yes or no). It refuses to overwrite either file, there is no --force, and it stops if there are
not exactly 25 files named Q01 to Q25 or if a marker is missing or malformed. It never touches the run 1 files.
"""
import csv
import os
import re
import sys

IN_DIR = "data/qa/run2"
ANSWERS = "data/qa/answers_run2.csv"
TOOL_USE = "data/qa/tool_use_run2.csv"
IDS = [f"Q{i:02d}" for i in range(1, 26)]
MARKER = re.compile(r"^\[tool:\s*(yes|no)\s*\]\s*$", re.I)


class StopRun(Exception):
    pass


def read_files(in_dir):
    if not os.path.isdir(in_dir):
        raise StopRun(f"missing folder {in_dir}")
    names = sorted(n for n in os.listdir(in_dir) if re.fullmatch(r"Q.*\.txt", n))
    if len(names) != 25:
        raise StopRun(f"expected exactly 25 files Q*.txt in {in_dir}, found {len(names)}")
    if [n[:-4] for n in names] != IDS:
        raise StopRun(f"the file names must be Q01.txt to Q25.txt in {in_dir}")
    out = []
    for n in names:
        with open(os.path.join(in_dir, n), encoding="utf-8") as f:
            text = f.read()
        first, _, rest = text.partition("\n")
        m = MARKER.match(first.strip())
        if not m:
            raise StopRun(f"{n}: the first line must be [tool: yes] or [tool: no]")
        out.append((n[:-4], rest.strip("\n"), m.group(1).lower()))
    return out


def run(in_dir=IN_DIR, answers_path=ANSWERS, tool_path=TOOL_USE, log=print):
    for p in (answers_path, tool_path):
        if os.path.exists(p):
            raise StopRun(f"refusing to overwrite {p}; there is no option to force")
    rows = read_files(in_dir)
    os.makedirs(os.path.dirname(answers_path) or ".", exist_ok=True)
    with open(answers_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "answer", "owner_grade", "final_number"])
        w.writerows([i, a, "", ""] for i, a, _ in rows)
    with open(tool_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "tool_used"])
        w.writerows([i, t] for i, _, t in rows)
    yes = sum(t == "yes" for _, _, t in rows)
    empty = sum(not a.strip() for _, a, _ in rows)
    log(f"merged {len(rows)} answers: tool yes {yes}, tool no {len(rows) - yes}, empty answers {empty}")
    log(f"wrote {answers_path} and {tool_path}")
    return rows


def main(argv=None, log=print):
    if argv:
        log("STOP: no options (there is no --force)")
        return 1
    try:
        run(log=log)
        return 0
    except StopRun as e:
        log(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
