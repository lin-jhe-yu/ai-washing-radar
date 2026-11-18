"""Check a Spark or single-machine RESULT line against expected numbers.

Usage: python src/analysis/check_result.py <text file with a RESULT line> <expected: JSON string or path to a JSON file>
The last RESULT line in the text file is used. Only the keys named in the expected JSON are compared; elapsed_s is always
ignored; key order does not matter; by_section is accepted with single or double quotes. Prints each field as OK or DIFF.
Exit code 0 if every expected field is OK, 1 otherwise (also when there is no RESULT line). Standard library only.
Example expected: {"files": 57, "errors": 0, "by_section": {"Business": 109}, "total_chars": 21386857}
"""
import ast
import json
import re
import sys

IGNORE = {"elapsed_s"}


def parse_result(line):
    """'RESULT a=1 b={...} c=2' -> {'a': 1, 'b': {...}, 'c': 2}. Numbers become int or float; braces become dict."""
    body = line.split("RESULT", 1)[1]
    out = {}
    pos = 0
    pat = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)=")
    while True:
        m = pat.match(body, pos)
        if not m:
            break
        key, start = m.group(1), m.end()
        if body[start:start + 1] == "{":
            end = body.index("}", start) + 1
            raw = body[start:end]
            try:
                val = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                val = json.loads(raw)
        else:
            m2 = re.compile(r"\S+").match(body, start)
            end = m2.end() if m2 else start
            raw = m2.group(0) if m2 else ""
            val = raw
            for conv in (int, float):
                try:
                    val = conv(raw)
                    break
                except ValueError:
                    pass
        out[key] = val
        pos = end
    return out


def last_result(text):
    lines = [l for l in text.splitlines() if l.startswith("RESULT")]
    return parse_result(lines[-1]) if lines else None


def compare(actual, expected):
    """Return a list of (key, status, expected, actual); status is OK or DIFF."""
    rows = []
    for k, want in expected.items():
        if k in IGNORE:
            continue
        got = actual.get(k, "<missing>")
        rows.append((k, "OK" if got == want else "DIFF", want, got))
    return rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__.split("\n")[0])
        print("usage: check_result.py <file> <expected JSON or JSON file>")
        return 2
    text = open(argv[0]).read()
    exp_arg = argv[1]
    expected = json.loads(exp_arg) if exp_arg.lstrip().startswith("{") else json.load(open(exp_arg))
    actual = last_result(text)
    if actual is None:
        print("DIFF no RESULT line found in " + argv[0])
        return 1
    rows = compare(actual, expected)
    for k, status, want, got in rows:
        print(f"{status} {k}: expected {want} actual {got}")
    return 0 if rows and all(r[1] == "OK" for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
