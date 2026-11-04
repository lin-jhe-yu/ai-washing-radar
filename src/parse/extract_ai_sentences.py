"""Extract AI-related sentences from dev-corpus 10-Ks, tagged by section.

Usage (from repo root):
    python src/parse/extract_ai_sentences.py

Outputs (all under data/dev/, git-ignored):
    ai_sentences.csv      one row per AI sentence
    section_stats.csv     one row per 10-K: section lengths + AI counts
    label_candidates.csv  up to 300 sentences for hand labeling
"""
import re
import time
from pathlib import Path

import lxml.html
import pandas as pd

SEED = 42
ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "data" / "dev"
MANIFEST = DEV / "manifest.csv"
RAW = DEV / "raw"

BLOCK_END = re.compile(rb"(?i)</(?:p|div|tr|td|th|li|h[1-6]|table)>|<br\s*/?>")
DROP_TAGS = {"script", "style", "ix:header"}
HEAD = re.compile(r"^item\s*(1a|1b|1c|1|2|3|4|5|6|7a|7|8|9a|9b|9)\b", re.I)
SENT_SPLIT = re.compile(r'(?<=[.!?])\s+(?=[A-Z\u201c"(])')
AI_RE = re.compile(
    r"\bAI\b|\bA\.I\.|artificial intelligence|machine learning|generative"
    r"|large language model|\bLLMs?\b|deep learning|neural network|ChatGPT"
    r"|natural language processing",
    re.I,
)
# "AI" is matched case-sensitively below to avoid the word "ai" in other contexts
AI_UPPER = re.compile(r"\bAI\b|\bA\.I\.")
AI_OTHER = re.compile(
    r"artificial intelligence|machine learning|\bgenerative\b|large language model"
    r"|\bLLMs?\b|deep learning|neural network|ChatGPT|natural language processing",
    re.I,
)
SECTION_NAME = {"1": "Business", "1a": "Risk Factors", "7": "MD&A"}


def html_to_text(raw: bytes) -> str:
    raw = BLOCK_END.sub(lambda m: m.group(0) + b"\n", raw)
    doc = lxml.html.fromstring(raw)
    for el in list(doc.iter()):
        if isinstance(el.tag, str) and el.tag.lower() in DROP_TAGS:
            el.drop_tree()
    text = doc.text_content().replace("\xa0", " ").replace("\u200b", "")
    lines = (re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n"))
    return "\n".join(ln for ln in lines if ln)


def extract_sections(text: str) -> dict:
    lines = text.split("\n")
    marks = []
    for i, ln in enumerate(lines):
        m = HEAD.match(ln)
        if m:
            marks.append((i, m.group(1).lower()))
    out = {"1": "", "1a": "", "7": ""}
    for j, (i, item) in enumerate(marks):
        if item not in out:
            continue
        k = j + 1
        while k < len(marks) and marks[k][1] == item:
            k += 1
        end = marks[k][0] if k < len(marks) else len(lines)
        body = "\n".join(lines[i + 1:end])
        if len(body) > len(out[item]):
            out[item] = body
    return out


def is_ai(s: str) -> bool:
    return bool(AI_UPPER.search(s) or AI_OTHER.search(s))


def ai_sentences(body: str) -> list[str]:
    seen, res = set(), []
    for line in body.split("\n"):
        for s in SENT_SPLIT.split(line):
            s = s.strip()
            if 30 <= len(s) <= 1500 and is_ai(s) and s not in seen:
                seen.add(s)
                res.append(s)
    return res


def main():
    t0 = time.time()
    m = pd.read_csv(MANIFEST, dtype=str)
    m = m[m.form == "10-K"].reset_index(drop=True)
    sent_rows, stat_rows = [], []
    for i, r in m.iterrows():
        path = RAW / "10-K" / r["year"] / f"{r['accession']}.html"
        if not path.exists():
            continue
        text = html_to_text(path.read_bytes())
        secs = extract_sections(text)
        stat = {"accession": r["accession"], "year": int(r["year"]),
                "total_chars": len(text)}
        for key, name in SECTION_NAME.items():
            ss = ai_sentences(secs[key])
            stat[f"len_{key}"] = len(secs[key])
            stat[f"ai_{key}"] = len(ss)
            for s in ss:
                sent_rows.append({
                    "accession": r["accession"], "cik": r["cik"],
                    "company": r["company"], "year": int(r["year"]),
                    "section": name, "sentence": s})
        stat_rows.append(stat)
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(m)} done ({time.time() - t0:.0f}s)")

    sents = pd.DataFrame(sent_rows)
    stats = pd.DataFrame(stat_rows)
    sents.to_csv(DEV / "ai_sentences.csv", index=False)
    stats.to_csv(DEV / "section_stats.csv", index=False)

    MIN = 1000  # chars; below this a section is treated as "not extracted"
    g = stats.groupby("year")
    summary = pd.DataFrame({
        "n_10k": g.size(),
        "item1_ok": g.apply(lambda d: (d.len_1 >= MIN).mean()).round(2),
        "item1a_ok": g.apply(lambda d: (d.len_1a >= MIN).mean()).round(2),
        "item7_ok": g.apply(lambda d: (d.len_7 >= MIN).mean()).round(2),
        "any_ai": g.apply(lambda d: ((d.ai_1 + d.ai_1a + d.ai_7) > 0).mean()).round(2),
        "ai_in_1a_or_7": g.apply(lambda d: ((d.ai_1a + d.ai_7) > 0).mean()).round(2),
    })
    print("\nPer-year summary (shares of 10-Ks; *_ok = section >= 1000 chars):")
    print(summary)
    print("\nAI sentences by section:")
    print(sents.section.value_counts())
    print(f"\nTotal AI sentences: {len(sents)}  |  runtime: {time.time() - t0:.0f}s")

    parts = []
    uniq = sents.drop_duplicates("sentence")
    for name in ("Business", "Risk Factors", "MD&A"):
        d = uniq[uniq.section == name]
        parts.append(d.sample(n=min(100, len(d)), random_state=SEED))
    cand = pd.concat(parts).sample(frac=1, random_state=SEED).reset_index(drop=True)
    cand.insert(0, "id", range(1, len(cand) + 1))
    cand["label"] = ""
    cand["notes"] = ""
    cand.to_csv(DEV / "label_candidates.csv", index=False)
    print(f"Label candidates: {len(cand)} -> data/dev/label_candidates.csv")


if __name__ == "__main__":
    main()